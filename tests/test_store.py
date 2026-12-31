import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ["F98_FAKE"] = "1"

from f98control import core, store
from f98control.core import Event, Lighting, Macro, Profile, Settings
from f98control.store import Store
from tests.test_core import full_profile


class StoreTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name, "data")
        self.s = Store(self.root)

    def corrupt(self):
        return [p for p in self.root.rglob("*.corrupt-*")]

    def test_folder(self):
        with mock.patch.dict(os.environ, {"XDG_DATA_HOME": "/x", "F98_FAKE": "0"}):
            self.assertEqual(store.data_dir(), Path("/x/f98-control"))
        with mock.patch.dict(os.environ, {"XDG_DATA_HOME": "/x", "F98_FAKE": "1"}):
            self.assertEqual(store.data_dir(), Path("/x/f98-control-fake"))

    def test_empty(self):
        s = self.s
        self.assertEqual((s.profiles(), s.macros(), s.settings(), s.last_sent(), s.clips()), ([], [], {}, {}, []))
        self.assertRaises(ValueError, s.load_profile, "x")
        self.assertRaises(ValueError, s.load_clip, "x")
        self.assertFalse(self.root.exists())

    def test_profiles(self):
        a, b = full_profile(), Profile("../b/ü")
        self.s.save_profile(a), self.s.save_profile(b)
        self.assertEqual(self.s.profiles(), ["../b/ü", "Töst 1"])
        self.assertEqual(self.s.load_profile("Töst 1"), a)
        self.assertEqual({p.parent for p in self.root.rglob("*.json")}, {self.root / "profiles"})
        self.assertRaises(ValueError, self.s.rename_profile, "../b/ü", "Töst 1")
        self.s.rename_profile("../b/ü", "B")
        self.assertEqual(self.s.profiles(), ["B", "Töst 1"])
        self.s.delete_profile("B")
        self.assertEqual(self.s.profiles(), ["Töst 1"])
        self.assertRaises(ValueError, self.s.save_profile, Profile(""))

    def test_similar_names_stay_apart(self):
        self.s.save_profile(Profile("a b")), self.s.save_profile(Profile("a-b"))
        self.assertEqual(self.s.profiles(), ["a b", "a-b"])

    def test_export_import(self):
        file = self.root.parent / "out.json"
        self.s.export_profile(full_profile(), file)
        self.assertEqual([self.s.import_profile(file).name for _ in range(3)], ["Töst 1", "Töst 1 (2)", "Töst 1 (3)"])
        file.write_text("{broken")
        self.assertRaises(ValueError, self.s.import_profile, file)
        self.assertEqual(file.read_text(), "{broken")

    def test_corrupt_files_set_aside(self):
        self.s.save_profile(Profile("good")), self.s.save_profile(Profile("bad"))
        self.s._profile("bad").write_text('{"format": 1')
        for name in ("macros.json", "settings.json", "last-sent.json"):
            (self.root / name).write_bytes(b"\xff\xfe junk")
        self.assertEqual(self.s.profiles(), ["good"])
        self.assertEqual((self.s.macros(), self.s.settings(), self.s.last_sent()), ([], {}, {}))
        self.assertEqual((len(self.corrupt()), len(self.s.problems)), (4, 4))
        self.assertIn(b"\xff\xfe junk", [p.read_bytes() for p in self.corrupt()])
        (self.root / "settings.json").write_text("[1]")
        self.assertEqual(self.s.settings(), {})
        self.assertEqual(len(self.corrupt()), 5)

    def test_failed_write_keeps_the_old_file(self):
        self.s.save_settings({"a": 1})
        with mock.patch.object(store.os, "replace", side_effect=OSError), self.assertRaises(OSError):
            self.s.save_settings({"a": 2})
        self.assertEqual(self.s.settings(), {"a": 1})
        self.assertEqual([p.name for p in self.root.iterdir()], ["settings.json"])

    def test_macros(self):
        macros = [Macro("a", [Event("key", 4, True, 20)]), Macro("b")]
        self.s.save_macros(macros)
        self.assertEqual(self.s.macros(), macros)

    def test_last_sent(self):
        self.s.record_sent(Profile(lighting=Lighting(4)), "lighting")
        self.s.record_sent(Profile(settings=Settings(sleep=3)), "settings")
        self.assertEqual(set(self.s.last_sent()), {"lighting", "settings"})
        last = self.s.last_profile()
        self.assertEqual((last.lighting.effect, last.settings.sleep), (4, 3))
        self.assertGreater(self.s.last_sent()["settings"]["at"], 0)
        (self.root / "last-sent.json").write_text(json.dumps({"settings": {"at": 0, "value": {"sleep": 99}}}))
        self.assertEqual(self.s.last_profile().settings, Settings())

    def test_unsure_parts(self):
        self.s.record_sent(Profile(lighting=Lighting(4)), "lighting", "settings")
        self.s.record_unsure(Profile(lighting=Lighting(7)), "lighting")
        self.assertNotIn("value", self.s.last_sent()["lighting"])
        last, sent, unsure = self.s.last_state()
        self.assertEqual((last.lighting.effect, sent, unsure), (7, {"settings"}, {"lighting"}))
        self.s.record_sent(Profile(lighting=Lighting(5)), "lighting")
        self.assertEqual(self.s.last_state()[1:], ({"lighting", "settings"}, set()))

    def test_a_bad_entry_counts_as_never_sent(self):
        self.s.record_sent(Profile(lighting=Lighting(4)), "lighting", "settings")
        state = self.s.last_sent()
        state["settings"]["value"]["sleep"] = 99
        (self.root / "last-sent.json").write_text(json.dumps(state))
        self.assertEqual(self.s.last_profile().lighting.effect, 4)
        self.assertEqual(self.s.last_state()[1], {"lighting"})

    def test_closed_files_stay_and_are_named_once(self):
        self.s.save_profile(Profile("open")), self.s.save_profile(Profile("shut")), self.s.save_macros([Macro("old")])
        shut, macros, real = self.s._profile("shut"), self.root / "macros.json", Path.read_text

        def read(path, *args, **kw):
            if path in (shut, macros):
                raise PermissionError(13, "Permission denied")
            return real(path, *args, **kw)
        with mock.patch.object(Path, "read_text", read):
            for _ in range(2):
                self.assertEqual((self.s.profiles(), self.s.macros()), (["open"], []))
        self.assertTrue(shut.exists() and macros.exists())
        self.assertEqual(self.s.bad, [shut.name, "macros.json"])
        self.assertIn("skipped (Permission denied)", self.s.problems[0])
        self.s.save_macros([Macro("new")])          # the closed file is not overwritten
        self.assertEqual(len(self.corrupt()), 1)
        self.assertIn("old", self.corrupt()[0].read_text())

    def test_deep_files(self):
        self.s.save_profile(Profile("x"))
        for path in (self.s._profile("x"), self.root / "macros.json", self.root / "last-sent.json"):
            path.write_text('{"a":' + "[" * 200000)
        self.assertEqual((self.s.profiles(), self.s.macros(), self.s.last_profile()), ([], [], Profile("Last sent")))
        self.assertEqual(len(self.corrupt()), 3)
        file = self.root / "in.json"
        for text in ("[" * 200000, "{broken", "\xff"):
            file.write_text(text, "latin-1")
            with self.assertRaisesRegex(ValueError, "not an F98 Control profile"):
                self.s.import_profile(file)

    def test_old_macros_are_kept_on_request(self):
        self.s.save_macros([Macro("a")], keep=True)
        self.s.save_macros([Macro("b")], keep=True)
        self.s.save_macros([Macro("c")])
        self.assertEqual([m["name"] for m in json.loads((self.root / "macros.json.bak").read_text())], ["a"])

    def test_old_mouse_codes_count_as_not_sent(self):
        self.s.record_sent(Profile(base={41: core.MOUSE["Left click"]}), "base")
        self.assertEqual(self.s.last_state()[1:], ({"base"}, set()))
        path = self.s.root / "last-sent.json"
        path.write_text(path.read_text().replace("01010100", "07010000"))
        state, sent, unsure = self.s.last_state()
        self.assertEqual((state.base[41], sent, unsure), (core.MOUSE["Left click"], set(), {"base"}))

    def test_clips(self):
        frames = [bytes([n]) * core.FRAME_BYTES for n in range(2)]
        self.s.save_clip("My clip", frames, [50, 60], {"fit": "fill"})
        self.assertEqual(self.s.clips(), [store.Clip("My clip", 2, {"fit": "fill"})])
        self.assertEqual(self.s.load_clip("My clip"), (frames, [50, 60]))
        self.s._clip("My clip").write_bytes(b"PK junk")
        self.assertEqual(self.s.clips(), [])
        self.assertEqual(len(self.corrupt()), 1)
        self.s.save_clip("x", frames, [5, 6])
        self.s.delete_clip("x")
        self.assertEqual(self.s.clips(), [])


if __name__ == "__main__":
    unittest.main()
