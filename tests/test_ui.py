"""The interface against the simulated keyboard, down to the bytes it receives."""
import copy
import errno
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

os.environ["F98_FAKE"] = "1"  # the real keyboard is refused while this is set
os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PIL import Image
from PySide6.QtCore import QEventLoop, QMimeData, QPointF, Qt, QTimer, QUrl
from PySide6.QtGui import QCloseEvent, QDropEvent
from PySide6.QtWidgets import QAbstractButton, QApplication, QSystemTrayIcon

from f98control import core, device, store
from f98control.core import Event, combo, macro_binding
from f98control.store import Store
from f98control.ui import app as ui, common, page_screen, page_settings, theme, worker

app = QApplication.instance() or QApplication([])
theme.install(app)
NAME = next(e.name for e in core.EFFECTS if e.id == 10)


def wait(ms):
    loop = QEventLoop()     # not QTest.qWait: that one keeps the worker thread from running
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


class Base(unittest.TestCase):
    trouble = None              # what opening the keyboard raises

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.kb = None
        self.questions, self.answer = [], True
        p = mock.patch.object(common, "ask", lambda _p, title, text, *_: self.questions.append(title) or self.answer)
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(device.Keyboard._stuck.clear)
        self.start()

    def open(self):
        if self.trouble:
            raise self.trouble
        self.kb = device.FakeKeyboard()
        return self.kb

    def start(self):
        self.w = ui.make(self.open, self.root / "data", True, self.root / "autostart.desktop")
        self.s = self.w.s
        self.said = []
        self.s.message.connect(lambda text, bad: self.said.append((text, bad)))
        self.s.worker.start()
        self.w.show()
        self.addCleanup(self.stop, self.w)
        self.until(lambda: self.s.status != "searching")

    def stop(self, w):
        if w is self.w:             # else a test stopped it before
            self.w = None
            w.shut_down()
            w.hide()
            w.deleteLater()

    def until(self, done, seconds=15):
        end = time.monotonic() + seconds
        while not done():
            self.assertLess(time.monotonic(), end, f"waited too long; status {self.s.status}, said {self.said}")
            wait(10)

    def page(self, name):
        self.w.go(name)
        return self.w.pages[name]

    def apply(self):
        self.w.apply_b.click()
        self.until(lambda: not self.s.busy)

    @property
    def memory(self):
        return self.kb.link.memory

    def starts(self, command, wanted):
        self.assertEqual(self.memory[command][:len(wanted)], wanted)


class Pages(Base):
    def test_starts_without_writing(self):
        self.assertEqual(self.s.status, "ready")
        self.assertEqual(list(self.w.pages),
                         ["Lighting", "Keys", "Macros", "Screen", "Live", "Games", "Profiles", "Settings"])
        for name in self.w.pages:
            self.page(name)
            wait(20)
        self.assertEqual(self.memory, {})
        self.assertEqual(self.s.changes(), [])
        self.assertFalse(self.w.apply_b.isEnabled())

    def test_games_entry_is_left_out_when_it_cannot_load(self):
        self.stop(self.w)
        with mock.patch.dict("sys.modules", {"f98control.games": None}):
            self.start()
        self.assertNotIn("Games", self.w.pages)
        self.page("Settings")

    def test_effect(self):
        panel = self.page("Lighting").effects
        panel.list.setCurrentRow(next(i for i in range(panel.list.count()) if panel.list.item(i).text() == NAME))
        panel.bright.slider.setValue(3)
        panel.color.pick((10, 20, 30))
        self.assertEqual(self.s.changes(), ["lighting"])
        self.apply()
        self.starts(device.LIGHT, core.encode_lighting(self.s.p.lighting))
        self.assertEqual((self.s.p.lighting.effect, self.s.p.lighting.brightness, self.s.p.lighting.rgb), (10, 3, (10, 20, 30)))
        self.assertEqual(self.s.changes(), [])

    def test_undo_redo_revert(self):
        panel = self.page("Lighting").effects
        before = self.s.p.lighting.effect
        panel.list.setCurrentRow(next(i for i in range(panel.list.count()) if panel.list.item(i).text() == NAME))
        self.w.undo.click()
        self.assertEqual(self.s.p.lighting.effect, before)
        self.w.redo.click()
        self.assertEqual(self.s.p.lighting.effect, 10)
        self.w.revert.click()
        self.assertEqual((self.s.p.lighting.effect, self.s.changes()), (before, []))

    def test_painting(self):
        page = self.page("Lighting")
        page.modes.group.button(1).click()
        paint = page.paint
        paint.color.pick((0, 255, 0))
        paint.set_tool("brush")
        for phase in ("press", "release"):
            paint._stroke(phase, core.KEY_ID["q"], QPointF(0, 0), Qt.MouseButton.LeftButton)
        paint.set_tool("fill")
        self.assertEqual(self.s.p.per_key.get(core.KEY_ID["q"].index), (0, 255, 0))
        self.apply()
        self.starts(device.COLORS, core.encode_colors(self.s.p.per_key))
        self.assertTrue(self.s.p.per_key_on)

    def test_keys(self):
        page = self.page("Keys")
        page.select("base", 55)
        page.assign(combo(1, 6))
        self.apply()
        self.assertEqual(self.questions, ["Replace what is on the keyboard"])
        self.starts(device.BASE, core.encode_layer({55: combo(1, 6)}, explicit=True))
        page.assign(core.DISABLED)
        self.apply()
        self.assertEqual(len(self.questions), 1, "asked only once")
        self.starts(device.BASE, core.encode_layer({55: core.DISABLED}, explicit=True))

    def test_refusing_the_question_sends_nothing(self):
        page = self.page("Keys")
        page.select("base", 55)
        page.assign(combo(1, 6))
        self.answer = False
        self.apply()
        self.assertEqual(self.memory, {})
        self.assertEqual(self.s.changes(), ["base"])

    def test_fn_key_and_fn_layer_are_locked(self):
        page = self.page("Keys")
        page.select("base", core.FN)
        page.assign(core.DISABLED)
        self.assertNotIn(core.FN, self.s.p.base)
        page.layers.group.button(1).click()
        for i in core.FN_FIXED:
            page.select("fn", i)
            page.assign(core.DISABLED)
        self.assertEqual((len(core.FN_FIXED), self.s.p.fn), (10, {}))
        page.select("fn", 55)
        page.assign(core.DISABLED)
        self.apply()
        self.starts(device.FN, core.encode_layer({55: core.DISABLED}))
        with mock.patch.object(device, "FN_LAYER_PROVEN", False):
            page.assign(core.DEFAULT)
        self.assertEqual(self.s.p.fn, {55: core.DISABLED})

    def test_locks_are_set_again_after_a_restart(self):
        self.s.edit("settings", lambda p: setattr(p.settings, "alt_tab_lock", True))
        self.apply()
        want = self.memory.pop(device.SETTINGS)
        self.s._connected("keyboard")
        self.until(lambda: device.SETTINGS in self.memory)
        self.assertEqual(self.memory[device.SETTINGS], want)

    def test_macro(self):
        page = self.page("Macros")
        page.new_macro()
        page._put([Event("key", 4, True, 30), Event("key", 4, False, 20)])
        page.assign()
        self.apply()
        self.assertFalse([t for t, bad in self.said if bad])
        self.starts(device.MACROS, core.encode_macros(self.s.p.macros))
        self.assertIn(macro_binding(0, 0), self.s.p.base.values())
        self.starts(device.BASE, core.encode_layer(self.s.p.base, explicit=True))

    def test_empty_macro_on_a_key_is_explained(self):
        self.page("Macros").new_macro()
        self.s.edit("base", lambda p: p.base.update({55: macro_binding(0, 0)}))
        self.apply()
        self.assertEqual(self.memory, {})
        self.assertIn("empty or does not exist", self.said[-1][0])

    def test_macro_file(self):
        page = self.page("Macros")
        page.new_macro()
        page._put([Event("key", 4, True, 30), Event("key", 4, False, 20)])
        path = self.root / "macro.json"
        page.export(False, str(path))
        page.import_(str(path))
        self.assertEqual(len(self.s.p.macros), 2)
        self.assertEqual(self.s.p.macros[0].events, self.s.p.macros[1].events)

    def test_settings(self):
        page = self.page("Settings")
        page.sleep.setCurrentIndex(0)
        page.sleep.activated.emit(0)
        page.locks["win_lock"].click()
        self.apply()
        self.assertTrue(self.s.p.settings.win_lock)
        self.starts(device.SETTINGS, core.encode_settings(self.s.p.settings))

    def test_autostart(self):
        page = self.page("Settings")
        page.auto.click()
        text = (self.root / "autostart.desktop").read_text()
        self.assertIn("F98_TRAY=1", text)
        page.auto.click()
        self.assertFalse((self.root / "autostart.desktop").exists())

    def test_diagnostics_hold_no_personal_data(self):
        self.s.last_error = f"io: {Path.home()}/secret"
        text = page_settings.diagnostics(self.s)
        self.assertNotIn(str(Path.home()), text)
        self.assertNotIn(Path.home().name, text)
        self.assertNotIn(os.uname().nodename, text)

    def test_profiles(self):
        page = self.page("Profiles")
        self.s.edit("lighting", lambda p: setattr(p.lighting, "effect", 10))
        with mock.patch.object(common, "prompt", lambda *_: "Work"):
            page.save_as()
        path = self.root / "work.json"
        page.export(str(path))
        page.import_(str(path))
        self.assertEqual(len(self.s.store.profiles()), 2)
        self.w.revert.click()
        page.use("Work")
        self.until(lambda: not self.s.busy and not self.s.changes())
        self.assertEqual(self.memory[device.LIGHT][0], core.encode_lighting(self.s.p.lighting)[0])
        self.assertEqual(self.s.p.lighting.effect, 10)

    def test_the_assumed_default_can_be_sent(self):
        """The keyboard may hold something else, so choosing what the app starts with is a change too."""
        page = self.page("Lighting")
        rows = [page.effects.list.item(i).text() for i in range(page.effects.list.count())]
        start = page.effects.list.currentRow()
        page.effects.list.setCurrentRow((start + 1) % len(rows))
        page.effects.list.setCurrentRow(start)
        self.assertEqual(self.s.changes(), ["lighting"])
        self.assertTrue(self.w.apply_b.isEnabled())

    def test_mouse_actions_carry_a_note(self):
        page = self.page("Keys")
        page.board.set_selected({13})
        page._picked()
        self.assertTrue(page.doubt.isHidden())
        page.assign(core.MOUSE["Right click"])
        self.assertFalse(page.doubt.isHidden())

    def test_sent_settings_are_remembered(self):
        self.s.edit("lighting", lambda p: setattr(p.lighting, "effect", 10))
        self.apply()
        self.stop(self.w)
        self.start()
        self.assertEqual((self.s.p.lighting.effect, self.s.changes()), (10, []))


class Live(Base):
    def test_live(self):
        page = self.page("Live")
        page.choose_engine("plasma")
        page.start()
        self.until(lambda: self.kb.link.commands.count(device.LIVE) > 3)
        self.assertTrue(page.on)
        page.stop()
        self.until(lambda: self.s.worker.engine is None)
        self.assertFalse(page.on)

    def refuse(self, result):
        page = self.page("Live")
        calls = []

        def frame(_):
            calls.append(1)
            if isinstance(result, Exception):
                raise result
            return result
        page.choose_engine("plasma")
        with mock.patch.object(self.kb, "live_frame", frame):
            page.start()
            self.until(lambda: len(calls) >= 1)
            wait(400)
        return page, calls

    def test_skipped_frames_are_no_error(self):
        page, calls = self.refuse(False)
        self.assertGreater(len(calls), 3)
        self.assertTrue(page.on)
        self.assertFalse([t for t, bad in self.said if bad])
        self.until(lambda: device.LIVE in self.kb.link.commands)

    def test_lasting_failure_stops_and_says_why(self):
        page, _ = self.refuse(device.DeviceError("io", "The keyboard refused."))
        self.assertFalse(page.on)
        self.assertEqual(self.s.status, "ready")
        self.assertIn("The keyboard refused.", [x.text() for x in page.findChildren(common.QLabel)])

    def test_games_borrow_the_lights(self):
        live = self.page("Live")
        live.start()
        self.until(lambda: self.s.worker.engine is not None)
        engine = self.s.worker.engine
        games = self.page("Games")
        self.w.activateWindow()
        games.board.setFocus()
        games._main()
        games._take()
        self.until(lambda: self.s.worker.engine is games.feed)
        self.page("Settings")
        self.until(lambda: self.s.worker.engine is engine)
        self.assertTrue(live.on)


class Screen(Base):
    def gif(self, frames=4, size=(480, 270)):
        colors = [(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 255)]
        pics = [Image.new("RGB", size, colors[i % 4]) for i in range(frames)]
        path = self.root / "clip.gif"
        pics[0].save(path, save_all=True, append_images=pics[1:], duration=100, loop=0)
        return path

    def ready(self, path):
        page = self.page("Screen")
        page.load(str(path))
        self.until(lambda: page.encoded)
        return page

    def test_drop_and_send(self):
        page = self.page("Screen")
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(str(self.gif()))])
        page.view.dropEvent(QDropEvent(QPointF(5, 5), Qt.DropAction.CopyAction, mime, Qt.MouseButton.LeftButton,
                                       Qt.KeyboardModifier.NoModifier))
        self.until(lambda: page.encoded)
        self.assertEqual((len(page.encoded), page.delays), (4, [50] * 4))
        self.assertIn("4 frames of 141", page.info.text())
        page.send.click()
        self.assertEqual(self.questions, ["Send to the keyboard"])
        self.until(lambda: not self.s.busy)
        sent = self.memory[device.SCREEN]
        self.starts(device.SCREEN, core.encode_screen(page.encoded, page.delays)[:20000])
        self.assertEqual(len(sent), core.PAGE * core.screen_pages(4))
        self.assertEqual(page.pages_done[0], page.pages_done[1])
        self.assertEqual(self.s.settings["last_screen"], page.name)

    def test_preview_is_what_is_sent(self):
        page = self.ready(self.gif())
        shown = page.view.pix.toImage().pixelColor(120, 60).getRgb()[:3]
        self.assertEqual(shown, tuple(int(x) for x in page_screen.as_seen(page.encoded[page.at])[60, 120]))

    def test_edits_change_the_result(self):
        page = self.ready(self.gif())
        first = page.encoded[0]
        page._set(rotate=90, fit="fit")
        self.until(lambda: page.encoded)
        self.assertNotEqual(page.encoded[0], first)
        page._trimmed(100, 300)
        self.until(lambda: page.encoded)
        self.assertEqual(len(page.encoded), 2)
        page.reset.click()
        self.until(lambda: len(page.encoded) == 4)

    def test_library(self):
        page = self.ready(self.gif())
        frames = list(page.encoded)
        with mock.patch.object(common, "prompt", lambda *_: "Clip"):
            page.save_clip()
        page.clip, page.encoded = None, []
        self.assertTrue(page.open_saved("Clip"))
        self.until(lambda: page.encoded)
        self.assertEqual(page.encoded, frames)
        box = page_screen.Library(page)
        self.assertEqual(box.list.count(), 1)
        box.delete()
        self.assertEqual(self.s.store.clips(), [])

    def test_bad_file(self):
        path = self.root / "bad.gif"
        path.write_bytes(b"not a picture")
        page = self.page("Screen")
        page.load(str(path))
        self.until(lambda: self.said)
        self.assertTrue(self.said[-1][1])
        self.assertFalse(page.send.isEnabled())

    def test_clock(self):
        page = self.page("Screen")
        page.set_clock.click()
        self.until(lambda: device.CLOCK in self.memory)
        self.until(lambda: self.said)
        self.assertEqual(self.said[-1], ("The keyboard's clock is set.", False))

    def hold_upload(self):
        page, gate = self.ready(self.gif()), threading.Event()
        self.addCleanup(gate.set)
        real = self.kb.upload_screen

        def slow(*args):
            gate.wait(10)
            return real(*args)
        self.kb.upload_screen = slow
        page.send.click()
        return page, gate

    def test_no_way_out_while_sending(self):
        page, gate = self.hold_upload()
        self.assertTrue(self.s.uploading)
        self.assertEqual(page.foot.currentIndex(), 1)
        self.assertFalse(page.tools.isEnabled() or self.w.apply_b.isEnabled())
        event = QCloseEvent()
        with mock.patch.object(QApplication, "quit") as leave:
            self.w.quit()
            self.w.has_tray or self.w.closeEvent(event)
            leave.assert_not_called()
        self.assertIn("being sent", self.w.toast.text())
        self.page("Lighting")
        self.assertTrue(self.w.sending.isVisible())
        with mock.patch.object(QApplication, "quit") as leave:
            gate.set()
            self.until(lambda: leave.called)
        self.assertFalse(self.s.busy)
        self.assertIn(device.SCREEN, self.memory)
        self.assertEqual(page.foot.currentIndex(), 0)

    def test_unplugged_while_sending(self):
        page = self.ready(self.gif())
        self.kb.link.unplug_after = 40
        page.send.click()
        self.until(lambda: not self.s.uploading)
        self.trouble = device.DeviceError("none", "No keyboard.")
        self.assertNotIn(device.SCREEN, self.memory)
        self.assertTrue(self.said[-1][1])
        self.assertEqual(self.s.settings["last_screen"], "")


class Trouble(Base):
    def check(self, kind, word):
        self.stop(self.w)
        self.trouble = device.DeviceError(kind, "Detail.")
        self.start()
        self.assertEqual(self.s.status, kind)
        self.assertTrue(self.w.banner.isVisible())
        self.assertIn(word, self.w.banner_text.text())
        self.s.edit("lighting", lambda p: setattr(p.lighting, "effect", 10))
        self.assertFalse(self.w.apply_b.isEnabled())
        self.assertTrue(self.w.revert.isEnabled())

    def test_none(self):
        self.check("none", "No keyboard found")
        self.trouble = None                     # plugged in: it connects by itself and can send
        self.until(lambda: self.s.status == "ready")
        self.apply()
        self.assertIn(device.LIGHT, self.memory)

    def test_busy(self):
        self.check("busy", "Another program")

    def test_no_permission(self):
        self.check("noperm", "may not open")
        self.assertTrue(self.w.banner_button.isVisible())
        box = page_settings.PermissionDialog(self.w, self.s.store.root)
        self.assertIn("/etc/udev/rules.d/70-aula-f98pro-v2.rules", box.commands)
        rule = (self.s.store.root / page_settings.RULE_NAME).read_text()
        self.assertIn('ATTRS{idProduct}=="800a"', rule)

    def test_the_built_in_rule_is_the_packaged_one(self):
        self.assertEqual([x for x in page_settings.rule_text().splitlines() if x and x[0] != "#"],
                         [x for x in page_settings.RULE.splitlines() if x[0] != "#"])

    def test_unplugged_while_applying(self):
        self.s.edit("lighting", lambda p: setattr(p.lighting, "effect", 10))
        self.kb.link.unplug_after = 2
        self.trouble = device.DeviceError("none", "No keyboard.")
        self.apply()
        self.until(lambda: self.s.status == "unplugged")
        self.assertIn("unplugged", self.w.banner_text.text())
        self.assertEqual(self.s.changes(), ["lighting"], "the change is kept")
        self.trouble = None
        self.until(lambda: self.s.status == "ready")
        self.apply()
        self.assertEqual(self.s.changes(), [])

    def test_quit_asks_about_unsent_changes(self):
        self.s.edit("lighting", lambda p: setattr(p.lighting, "effect", 10))
        self.answer = False
        with mock.patch.object(QApplication, "quit") as leave:
            self.w.quit()
            leave.assert_not_called()
            self.answer = True
            self.w.quit()
            leave.assert_called_once()


TAP = [Event("key", 4, True, 30), Event("key", 4, False, 20)]
FRAME = bytes(core.FRAME_BYTES)


def full(*_):
    raise OSError(errno.ENOSPC, "No space left on device")


class Kept(Base):
    """Macros, and the record of what was sent, survive mistakes, a full disk and an early end."""
    def effect(self, n):
        self.s.edit("lighting", lambda p: setattr(p.lighting, "effect", n))

    def again(self):
        self.stop(self.w)
        self.start()

    def saved(self, name="macros.json"):
        return [m["name"] for m in json.loads((self.s.store.root / name).read_text())]

    def two_macros(self):
        self.s.edit("macros", lambda p: p.macros.extend([core.Macro("One", TAP), core.Macro("Two", TAP)]))

    def slow(self, name):
        gate, real = threading.Event(), getattr(self.kb, name)
        self.addCleanup(gate.set)
        setattr(self.kb, name, lambda *a: (gate.wait(10), real(*a)))
        return gate

    # ---- macros
    def test_revert_asks_before_macros_go(self):
        self.two_macros()
        self.answer = False
        self.w.revert.click()
        self.assertEqual((self.questions, len(self.s.p.macros)), (["Replace macros"], 2))
        self.answer = True
        self.w.revert.click()
        self.s.flush()
        self.assertEqual((self.saved(), self.saved("macros.json.bak")), ([], ["One", "Two"]))
        self.w.undo.click()
        self.s.flush()
        self.assertEqual(self.saved(), ["One", "Two"])
        self.effect(10)
        self.apply()
        self.questions.clear()
        self.effect(5)
        self.w.revert.click()
        self.assertEqual(self.questions, [], "no macro is lost")

    def test_a_profile_asks_before_macros_go(self):
        self.two_macros()
        self.apply()
        self.s.store.save_profile(core.Profile("Plain", macros=[core.Macro("One", TAP)]))
        page = self.page("Profiles")
        page.fill("Plain")
        said = []
        with mock.patch.object(common, "ask", lambda _p, title, text, *_: said.append(text)):
            page.use()
            page.open()
        self.assertEqual((len(said), len(self.s.p.macros), self.s.changes()), (2, 2, []))
        self.assertIn("1 of your 2 saved macros", said[0])
        page.use()
        self.until(lambda: not self.s.busy)
        self.s.flush()
        self.assertEqual((self.saved(), self.saved("macros.json.bak")), (["One"], ["One", "Two"]))

    def test_huge_macro_files_are_refused(self):
        path = self.root / "huge.json"
        path.write_text(json.dumps({"format": "f98-control-macros", "version": 1, "macros": [
            {"name": "x", "events": [["key", 4, True, 10]] * 400}]}))
        self.page("Macros").import_(str(path))
        self.assertEqual(self.s.p.macros, [])
        self.assertIn("holds 401 steps and macros, and the keyboard has room for 333", self.said[-1][0])

    # ---- a failed or broken-off Apply
    def damage(self):
        self.effect(10)
        self.apply()
        self.effect(5)
        self.kb.link.bad_sums = 2           # stored, but damaged
        self.apply()
        self.assertEqual((self.memory[device.LIGHT][0], self.s.changes()), (5, ["lighting"]))

    def test_a_failed_apply_stays_open(self):
        self.damage()
        self.w.undo.click()
        self.assertEqual((self.s.p.lighting.effect, self.s.changes()), (10, ["lighting"]))
        self.w.redo.click()
        self.w.revert.click()
        self.assertEqual((self.s.p.lighting.effect, self.s.changes()), (10, ["lighting"]))
        self.assertTrue(self.w.apply_b.isEnabled())
        self.apply()
        self.assertEqual((self.memory[device.LIGHT][0], self.s.changes()), (10, []))
        self.again()
        self.assertEqual((self.s.p.lighting.effect, self.s.changes()), (10, []))

    def test_a_failed_apply_stays_open_after_a_restart(self):
        self.damage()
        self.assertNotIn("value", self.s.store.last_sent()["lighting"])
        self.again()
        self.assertEqual((self.s.p.lighting.effect, self.s.changes()), (5, ["lighting"]))
        self.apply()
        self.again()
        self.assertEqual((self.s.p.lighting.effect, self.s.changes()), (5, []))

    def test_nothing_is_open_when_nothing_was_sent(self):
        self.effect(10)
        self.apply()
        self.effect(5)
        with mock.patch.object(self.s.worker, "submit", lambda job, done: done(None, device.DeviceError("none", "Gone."))):
            self.w.apply_b.click()
        self.w.undo.click()
        self.assertEqual((self.s.p.lighting.effect, self.s.changes()), (10, []))

    def test_a_crash_while_sending_is_noticed(self):
        self.effect(10)
        self.apply()
        self.effect(5)
        seen, real = [], self.kb.apply_profile
        self.kb.apply_profile = lambda *a: (seen.append(self.s.store.last_sent()["lighting"]), real(*a))
        self.apply()
        self.assertEqual([(set(e), e.get("unsure", {}).get("effect")) for e in seen], [({"at", "unsure"}, 5)])

    # ---- a full disk
    def test_full_disk_macros(self):
        with mock.patch.object(store, "write_atomic", full):
            self.two_macros()
            self.s.saver.stop()
            self.s._save_macros()
            self.assertIn("Could not save the macros", self.said[-1][0])
            with mock.patch.object(self.s, "changes", list), mock.patch.object(QApplication, "quit") as leave:
                self.answer = False
                self.w.quit()
                leave.assert_not_called()
            self.assertEqual(self.questions, ["Quit"])
            self.assertTrue(self.s.retry.isActive())
        self.s.retry.timeout.emit()
        self.assertEqual(self.saved(), ["One", "Two"])
        self.assertEqual((self.s.unsaved, self.said[-1]), ({}, ("Everything is saved now.", False)))

    def test_full_disk_does_not_look_like_success(self):
        self.effect(10)
        with mock.patch.object(store, "write_atomic", full):
            self.apply()
            self.assertEqual([bad for _, bad in self.said], [True])
            self.assertIn("Could not save what was sent", self.w.toast.text())
        self.assertEqual(self.s.changes(), [])
        self.s.retry.timeout.emit()
        self.again()
        self.assertEqual((self.s.p.lighting.effect, self.s.changes()), (10, []))

    # ---- bad files
    def test_bad_files_do_not_stop_the_start(self):
        s = self.s.store
        for name in ("Good", "Shut", "Deep"):
            s.save_profile(core.Profile(name))
        self.two_macros()
        self.s.flush()
        s._profile("Deep").write_text('{"a":' + "[" * 200000)
        shut, real = (s._profile("Shut"), s.root / "macros.json"), Path.read_text

        def read(path, *args, **kw):
            if path in shut:
                raise PermissionError(13, "Permission denied")
            return real(path, *args, **kw)
        self.stop(self.w)
        with mock.patch.object(Path, "read_text", read):
            self.start()
        self.assertEqual(self.s.store.profiles(), ["Good", "Shut"])
        self.assertTrue(all(p.exists() for p in shut))
        for name in (shut[0].name, "macros.json", s._profile("Deep").name):
            self.assertIn(name, self.w.toast.text())

    def test_a_failed_import_says_why(self):
        path = self.root / "deep.json"
        path.write_text("[" * 200000)
        self.page("Profiles").import_(str(path))
        self.assertEqual(self.said, [("This is not an F98 Control profile.", True)])

    def test_a_damaged_clip_is_named(self):
        s = self.s.store
        s.save_clip("C", [FRAME], [5])
        s._clip("C").write_bytes(b"PK junk")
        box = page_screen.Library(self.page("Screen"))
        self.assertIn(s._clip("C").name, box.bad.text())
        self.assertFalse(box.bad.isHidden())

    def test_a_bad_record_is_not_what_was_sent(self):
        self.effect(10)
        self.apply()
        path = self.s.store.root / "last-sent.json"
        d = json.loads(path.read_text())
        d["lighting"]["value"]["effect"] = 99
        path.write_text(json.dumps(d))
        self.again()
        self.assertNotIn("lighting", self.s.known)

    # ---- the end
    def test_quit_waits_for_apply(self):
        self.effect(10)
        gate = self.slow("apply_profile")
        self.w.apply_b.click()
        with mock.patch.object(QApplication, "quit") as leave:
            self.w.quit()
            leave.assert_not_called()
            self.assertIn("closes when that is done", self.w.toast.text())
            gate.set()
            self.until(lambda: leave.called)
        self.assertEqual(self.questions, [])
        self.again()
        self.assertEqual((self.s.p.lighting.effect, self.s.changes()), (10, []))

    def test_the_end_of_the_session_records_what_was_sent(self):
        self.effect(10)
        gate = self.slow("apply_profile")
        self.w.apply_b.click()
        threading.Timer(.2, gate.set).start()
        self.again()                        # shuts down at once, as when the desktop ends the app
        self.assertEqual((self.s.p.lighting.effect, self.s.changes()), (10, []))

    def test_upload_with_other_jobs_around_it(self):
        for before, after in ((1, 0), (0, 1), (2, 2)):
            with self.subTest(before=before, after=after):
                clock, gate = self.slow("set_clock"), self.slow("upload_screen")
                add = lambda n: [self.s.worker.submit(lambda kb: kb.set_clock(datetime.now()), lambda *_: 0) for _ in range(n)]
                add(before)
                self.assertTrue(self.s.upload([FRAME], [5], "x"))
                add(after)
                clock.set()
                wait(150)
                self.assertTrue(self.s.worker.sending)
                with mock.patch.object(worker, "PATIENCE", .2, create=True):
                    threading.Timer(1, gate.set).start()
                    self.w.shut_down()
                self.assertFalse(self.s.worker.thread_.is_alive() or self.s.worker.sending)
                self.assertEqual(self.memory[device.SCREEN], core.encode_screen([FRAME], [5]))
                self.assertEqual(self.s.settings["last_screen"], "x")
                self.again()

    def test_signals_wait_for_the_upload(self):
        """The whole app in processes of its own, told to end in the middle of an upload."""
        runs = [(how, *jobs, shown) for how in ("term", "quit") for jobs in ((1, 0), (0, 1), (1, 1)) for shown in (0, 1)]
        procs = []
        for n, run in enumerate(runs):
            env = {**os.environ, "PYTHONPATH": str(Path(core.__file__).parents[1]), "HOME": str(self.root),
                   "XDG_DATA_HOME": str(self.root / str(n))}
            procs.append(subprocess.Popen([sys.executable, "-c", CHILD, *map(str, run)], env=env, text=True,
                                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT))
            self.addCleanup(procs[-1].kill)
            self.addCleanup(procs[-1].stdout.close)
        for run, p in zip(runs, procs):
            with self.subTest(run=run):
                self.assertEqual(p.communicate(timeout=20)[0].split("\n"), ["told", "whole", "noted", ""])
                self.assertEqual(p.returncode, 0)

    # ---- true words
    def test_use_sends_every_part(self):
        self.effect(10)
        self.apply()
        p = copy.deepcopy(self.s.p)
        p.name, p.fn = "Work", {3: core.DISABLED}
        self.s.store.save_profile(p)
        self.memory[device.LIGHT] = b"changed with the Fn keys"
        self.page("Profiles").use("Work")
        self.until(lambda: not self.s.busy)
        self.starts(device.LIGHT, core.encode_lighting(p.lighting))
        self.assertTrue({device.MACROS, device.BASE, device.FN, device.SETTINGS} <= set(self.memory))
        self.assertEqual(self.said[-1], ("“Work” is on the keyboard.", False))
        self.assertEqual(self.s.changes(), [])

    def test_live_tells_who_has_the_keys(self):
        page = self.page("Live")
        page.start()
        self.assertIn("On the keyboard now", page.note.text())
        self.assertIn("Live:", self.w.state.text())
        gate = self.slow("upload_screen")
        self.s.upload([FRAME], [5], "x")
        self.assertIn("Waiting until the picture is sent", page.note.text())
        self.assertNotIn("Live:", self.w.state.text())
        gate.set()
        self.until(lambda: not self.s.busy)
        self.assertIn("On the keyboard now", page.note.text())
        games = self.w.pages["Games"]
        games._take()
        self.until(lambda: self.s.worker.engine is games.feed)
        wait(30)
        self.assertIn("Waiting while a game has the keys", page.note.text())
        self.assertNotIn("Live:", self.w.state.text())

    def test_the_command_line_is_noticed(self):
        self.s.edit("base", lambda p: p.base.update({55: combo(1, 6)}))
        other = copy.deepcopy(self.s.sent)
        other.lighting.effect, other.base = 7, {3: core.DISABLED}
        Store(self.s.store.root).record_sent(other, "lighting", "per_key", "per_key_on", "base")
        self.until(lambda: self.s.sent.lighting.effect == 7)
        self.assertEqual((self.s.p.lighting.effect, self.s.p.base, self.s.changes()), (7, {55: combo(1, 6)}, ["base"]))
        self.assertIn("Another program", self.said[-1][0])
        said = len(self.said)
        self.apply()
        wait(2500)
        self.assertEqual(len(self.said), said + 1, "its own notes are no news")

    def test_the_command_line_does_not_replace_macros(self):
        self.two_macros()
        self.apply()
        other = core.Profile("x", macros=[core.Macro("New", TAP), core.Macro("Two", TAP)],
                             base={3: macro_binding(0, 0), 4: macro_binding(1, 0)})
        Store(self.s.store.root).record_sent(other, "macros", "base")
        self.until(lambda: self.s.sent.base)
        self.assertEqual([m.name for m in self.s.p.macros], ["One", "Two", "New"])
        self.assertEqual(self.s.p.base, {3: macro_binding(2, 0), 4: macro_binding(1, 0)})

    def test_closing_looks_for_the_tray_again(self):
        with mock.patch.object(QSystemTrayIcon, "isSystemTrayAvailable", return_value=True), \
                mock.patch.object(QApplication, "quit"):
            self.w.close()
            self.assertFalse(self.w.isVisible())
            self.assertIsNotNone(self.w.tray)
        self.w.show_up()
        with mock.patch.object(QSystemTrayIcon, "isSystemTrayAvailable", return_value=False), \
                mock.patch.object(QApplication, "quit") as leave:
            self.w.close()
            leave.assert_called_once()


CHILD = """
import os, signal, sys
from datetime import datetime
from PySide6.QtCore import QTimer
from f98control import core, device
from f98control.ui import app, common, worker
how, (before, after, shown) = sys.argv[1], map(int, sys.argv[2:])
sys.argv[1:] = []
device.PAGE_SECONDS, worker.PATIENCE = .04, .3
common.ask = lambda *_: True
app.QSystemTrayIcon.isSystemTrayAvailable = staticmethod(lambda: True)
kbs, wins, make = [], [], app.make


def connect():
    kbs.append(device.FakeKeyboard(realtime=True))
    return kbs[-1]


def made(**kw):
    wins.append(make(connect, **kw))
    wins[0].s.worker.connected.connect(go)
    return wins[0]


def go():
    w = wins[0]
    w.setVisible(bool(shown))
    clock = lambda n: [w.s.worker.submit(lambda kb: kb.set_clock(datetime.now()), lambda *_: 0) for _ in range(n)]
    clock(before)
    w.s.upload([bytes(core.FRAME_BYTES)] * 4, [5] * 4, "x")
    clock(after)
    QTimer.singleShot(900, end)


def end():
    print("told", flush=True)
    os.kill(os.getpid(), signal.SIGTERM) if how == "term" else wins[0].quit()


app.make = made
code = app.main()
print("whole" if device.SCREEN in kbs[0].link.memory else f"cut at page {kbs[0].link._page}")
print("noted" if wins[0].s.settings["last_screen"] == "x" else "not noted", flush=True)
sys.exit(code)
"""


class Look(Base):
    def test_no_button_is_cut_off_at_the_smallest_size(self):
        self.w.resize(self.w.minimumSize())
        self.page("Macros").new_macro()
        for name in self.w.pages:
            self.page(name)
            wait(30)
            for b in self.w.findChildren(QAbstractButton):
                if b.isVisible() and b.text():
                    self.assertGreaterEqual(b.width() + 1, b.sizeHint().width(), f"{name}: {b.text()}")

    def test_everything_clickable_has_a_name(self):
        nameless = [b for b in self.w.findChildren(QAbstractButton) if not (b.text() or b.accessibleName() or b.toolTip())
                    and b.parent().metaObject().className() not in ("QTabBar", "QTableWidget")]
        self.assertEqual([(b, b.parent()) for b in nameless], [])


if __name__ == "__main__":
    unittest.main()
