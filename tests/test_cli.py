import contextlib
import io
import os
import signal
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ["F98_FAKE"] = "1"

from PIL import Image

from f98control import __main__, cli, core, device
from f98control.core import Lighting, Profile, Settings, combo
from f98control.store import Store


class Cli(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.kb = device.FakeKeyboard()
        self.connect = mock.Mock(return_value=self.kb)
        for patch in (mock.patch.dict(os.environ, {"XDG_DATA_HOME": tmp.name}),
                      mock.patch.object(device, "connect", self.connect),
                      mock.patch.object(device, "find", side_effect=AssertionError)):
            patch.start(), self.addCleanup(patch.stop)

    def run_cli(self, *args, code=0, stdin=""):
        out, err = io.StringIO(), io.StringIO()
        self.kb.link.closed = False
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), mock.patch("sys.stdin", io.StringIO(stdin)):
            try:
                result = cli.main(list(args))
            except SystemExit as e:
                result = e.code
        self.assertEqual(result, code, err.getvalue())
        return out.getvalue() + err.getvalue()

    @property
    def memory(self):
        return self.kb.link.memory

    def test_light(self):
        self.run_cli("light", "static", "--color", "ff0000")
        self.assertEqual(self.memory[0x13], core.encode_lighting(Lighting(1, (255, 0, 0))))
        self.run_cli("light", "single-on", "--rainbow", "--speed", "1", "--brightness", "2", "--direction", "1")
        self.assertEqual(self.memory[0x13], core.encode_lighting(Lighting(2, rainbow=True, brightness=2, speed=1, direction=1)))
        self.assertEqual(Store().last_profile().lighting.effect, 2)
        self.assertIn("glittering", self.run_cli("light", "disco", code=2))
        self.run_cli("light", "1", "--speed", "6", code=2)
        self.run_cli("light", "1", "--color", "red", code=2)

    def test_color(self):
        self.run_cli("color", "w=ff0000", "num_5=00ff00")
        self.assertEqual(self.memory[0x23], core.encode_colors({39: (255, 0, 0), 69: (0, 255, 0)}))
        self.run_cli("color", "--keep", "a=0000ff")
        self.assertEqual(set(Store().last_profile().per_key), {39, 69, 56})
        self.run_cli("color", "--all", "111111", "w=222222", "--brightness", "1")
        self.assertEqual(self.memory[0x23][156:164], b"\x27\x22\x22\x22\x28\x11\x11\x11")
        self.assertIn("num_enter", self.run_cli("color", "nokey=ffffff", code=2))
        self.run_cli("color", code=1)

    def test_clock_and_status(self):
        self.run_cli("clock")
        self.assertIn(0x28, self.memory)
        self.run_cli("light", "off")
        text = self.run_cli("status", "--ping")
        self.assertIn("It answers", text)
        self.assertIn("lighting", text)
        self.assertIn("cannot report", text)

    def test_status_without_keyboard(self):
        empty = self.dir / "no-usb"     # not the keyboard that is really plugged in
        with mock.patch.object(device, "fake_wanted", lambda: False), mock.patch.object(device, "find", lambda: None), \
                mock.patch.object(device.why_missing, "__defaults__", (str(empty),)):
            self.assertIn("No F98 Pro found", self.run_cli("status", code=1))

    def test_settings_keep_the_rest_and_ask_once(self):
        self.assertIn("cannot be read", self.run_cli("sleep", "30", code=1))
        self.assertEqual(self.memory, {})
        self.run_cli("--yes", "sleep", "30")
        self.assertIn("locks win", self.run_cli("lock", "win", "on"))
        self.assertEqual(self.memory[0x17], core.encode_settings(Settings(win_lock=True, sleep=3)))
        self.run_cli("lock", "win", "off")
        self.assertEqual(self.memory[0x17], core.encode_settings(Settings(sleep=3)))

    def test_dry_run_never_connects(self):
        lines = self.run_cli("--dry-run", "light", "static", "--color", "ff0000").splitlines()
        packets = [bytes.fromhex(line.split(None, 1)[1]) for line in lines]
        self.assertEqual([len(p) for p in packets], [65] * 5)
        self.assertEqual([p[1:3] for p in packets], [b"\x04\x18", b"\x04\x13", b"\x01\xff", b"\x04\x02", b"\x04\xf0"])
        self.assertEqual(packets[2][1:], core.encode_lighting(Lighting(1, (255, 0, 0))))
        for args in (("sleep", "5"), ("clock",), ("color", "a=ffffff"), ("status", "--ping")):
            self.run_cli("--dry-run", *args)
        self.connect.assert_not_called()
        self.assertEqual(Store().last_sent(), {})

    def test_screen(self):
        file = self.dir / "a.gif"
        frames = [Image.new("RGB", (60, 40), c) for c in ("red", "blue")]
        frames[0].save(file, save_all=True, append_images=frames[1:], duration=[100, 200])
        self.assertIn("2 frames", self.run_cli("screen", str(file), "--fit", "fill"))
        got, delays = core.decode_screen(self.memory[0x72])
        self.assertEqual((len(got), delays), (2, [100 // device.SCREEN_DELAY_MS, 200 // device.SCREEN_DELAY_MS]))
        self.assertEqual((got[0][:2], got[1][:2]), (b"\x00\xf8", b"\x1f\x00"))
        pages = [l for l in self.run_cli("--dry-run", "--full", "screen", str(file)).splitlines() if l.startswith("page")]
        self.assertEqual({len(bytes.fromhex(l[7:])) for l in pages}, {4097})
        self.assertIn("could not be found", self.run_cli("screen", str(self.dir / "none.png"), code=1))

    def test_interrupt_does_not_stop_an_upload(self):
        file = self.dir / "a.png"
        Image.new("RGB", (24, 13)).save(file)
        real, pages = self.kb.link._write, []

        def write(report):
            pages.append(1)
            if len(pages) == 3:
                os.kill(os.getpid(), signal.SIGINT)
            return real(report)
        before = signal.getsignal(signal.SIGINT)
        with mock.patch.object(self.kb.link, "_write", write):
            self.assertIn("cannot be stopped", self.run_cli("screen", str(file)))
        self.assertEqual(len(pages), 16)
        self.assertIs(signal.getsignal(signal.SIGINT), before)

    def test_profiles(self):
        self.assertIn("No profiles", self.run_cli("profile", "list"))
        p = Profile("Work", base={55: combo(1)}, fn={2: combo(0, 4)})
        file = self.dir / "p.json"
        Store().export_profile(p, file)
        self.assertIn("Work", self.run_cli("profile", "import", str(file)))
        self.assertEqual(self.run_cli("profile", "list"), "Work\n")
        self.run_cli("profile", "export", "Work", str(self.dir / "q.json"))
        self.assertEqual((self.dir / "q.json").read_bytes(), file.read_bytes())
        self.run_cli("profile", "apply", "Work", code=1)  # asks first
        self.assertEqual(self.memory, {})
        self.run_cli("-y", "profile", "apply", "Work")
        self.assertEqual(set(self.memory), {0x15, 0x11, 0x17, 0x13, 0x27})
        self.assertIn("fn", Store().last_sent())
        self.run_cli("profile", "apply", "Work")  # not asked again
        self.assertIn("no profile", self.run_cli("profile", "apply", "Nope", code=1))
        self.assertIn("f98control:", self.run_cli("profile", "import", str(self.dir / "none.json"), code=1))

    def test_failures(self):
        self.kb.link.bad_acks = {0: None}
        self.assertIn("did not confirm", self.run_cli("light", "1", code=1))
        self.assertEqual({k for entry in Store().last_sent().values() for k in entry}, {"at", "unsure"})
        self.assertIn("may not have arrived", self.run_cli("status"))
        self.connect.side_effect = device.DeviceError("noperm", "No permission")
        self.assertIn("No permission", self.run_cli("clock", code=1))

    def test_main_picks_window_or_command(self):
        app = mock.MagicMock()
        app.main.return_value = 7
        with mock.patch.dict(sys.modules, {"f98control.ui": mock.MagicMock(app=app), "f98control.ui.app": app}):
            with mock.patch.object(sys, "argv", ["f98control"]):
                self.assertEqual(__main__.main(), 7)
            with mock.patch.object(sys, "argv", ["f98control", "profile", "list"]), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(__main__.main(), 0)
        app.main.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
