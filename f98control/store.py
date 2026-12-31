"""What the app keeps on disk: profiles, macros, settings, the last sent state and screen clips.

Every write replaces the whole file at once. A damaged file is renamed to *.corrupt-<time>, never deleted. One that
cannot be opened stays where it is, and is renamed the same way only when something new has to be written there.
Both are noted in `Store.problems`.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import tempfile
import time
import zipfile
import zlib
from pathlib import Path
from typing import NamedTuple

from . import core
from .core import Macro, Profile
from .device import fake_wanted


DAMAGED = (ValueError, LookupError, TypeError, AttributeError, ArithmeticError, RuntimeError, EOFError,
           zipfile.BadZipFile, zlib.error)      # includes broken JSON and text, and JSON nested too deeply
MAX_IMPORT = 5_000_000


class Clip(NamedTuple):
    name: str
    frames: int
    meta: dict  # whatever the interface saved with it


def data_dir() -> Path:
    """The simulated keyboard gets its own folder, so that trying things out never counts as sent."""
    base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    return base / ("f98-control-fake" if fake_wanted() else "f98-control")


def write_atomic(path: Path, data: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name[:40]}.")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _json(value) -> bytes:
    return json.dumps(value, indent=1, ensure_ascii=False).encode()


def _file_name(name: str) -> str:
    """Readable, safe on any disk, and different for different names."""
    slug = re.sub(r"[^A-Za-z0-9]+", "-", name).strip("-")[:40] or "x"
    return f"{slug}-{hashlib.sha1(name.encode()).hexdigest()[:8]}"


class Store:
    def __init__(self, root: Path | str | None = None):
        self.root = Path(root) if root else data_dir()
        self.problems: list[str] = []
        self.bad: list[str] = []        # the names of those files
        self.closed: set[Path] = set()  # could not be opened, and are still there

    # ---- reading and writing with care
    def _trouble(self, path, text):
        self.problems.append(f"{path.name} {text}")
        self.bad.append(path.name)

    def _aside(self, path) -> Path:
        aside = path.with_name(f"{path.name}.corrupt-{time.time_ns()}")
        os.replace(path, aside)
        self.closed.discard(path)
        return aside

    def _write(self, path: Path, data: bytes):
        if path in self.closed and path.exists():
            self._aside(path)
        write_atomic(path, data)

    def _read(self, path: Path, parse, default=None):
        try:
            value = parse(path)
            self.closed.discard(path)
            return value
        except FileNotFoundError:
            return default
        except (*DAMAGED, OSError) as e:
            why = getattr(e, "strerror", None) or e
            try:
                if not isinstance(e, OSError):
                    self._trouble(path, f"could not be read and was set aside as {self._aside(path).name} ({why}).")
                    return default
            except OSError:
                pass
            if path not in self.closed:         # said once
                self.closed.add(path)
                self._trouble(path, f"could not be read and was skipped ({why}).")
            return default

    def _load(self, name, kind):
        def parse(path):
            value = json.loads(path.read_text("utf-8"))
            if not isinstance(value, kind):
                raise ValueError("unexpected content")
            return value
        return self._read(self.root / name, parse, kind())

    # ---- profiles
    def _profile(self, name) -> Path:
        return self.root / "profiles" / f"{_file_name(name)}.json"

    def profiles(self) -> list[str]:
        found = (self._read(p, _parse_profile) for p in sorted((self.root / "profiles").glob("*.json")))
        return sorted((p.name for p in found if p), key=str.casefold)

    def load_profile(self, name: str) -> Profile:
        profile = self._read(self._profile(name), _parse_profile)
        if profile is None:
            raise ValueError(f"There is no profile called {name!r}.")
        return profile

    def save_profile(self, profile: Profile):
        self._write(self._profile(profile.check().name), _json(profile.to_dict()))

    def delete_profile(self, name: str):
        self._profile(name).unlink(missing_ok=True)

    def rename_profile(self, old: str, new: str) -> Profile:
        profile = self.load_profile(old)
        if new != old:
            if self._profile(new).exists():
                raise ValueError(f"There is already a profile called {new!r}.")
            profile.name = new
            self.save_profile(profile)
            self.delete_profile(old)
        return profile

    def export_profile(self, profile: Profile, path):
        write_atomic(Path(path), _json(profile.check().to_dict()))

    def import_profile(self, path) -> Profile:
        """Saves the file as a new profile, renamed if the name is taken. The file itself is left alone."""
        try:
            if Path(path).stat().st_size > MAX_IMPORT:
                raise ValueError("The file is too large.")
            profile = Profile.from_dict(json.loads(Path(path).read_text("utf-8-sig")))
        except (json.JSONDecodeError, UnicodeDecodeError, RecursionError) as e:
            raise ValueError("This is not an F98 Control profile.") from e
        wanted, n = profile.name, 2
        while self._profile(profile.name).exists():
            profile.name, n = f"{wanted[:54]} ({n})", n + 1
        self.save_profile(profile)
        return profile

    # ---- macro library, app settings, last sent state
    def macros(self) -> list[Macro]:
        def parse(path):
            value = json.loads(path.read_text("utf-8"))
            if not isinstance(value, list):
                raise ValueError("unexpected content")
            return [Macro.from_dict(m) for m in value]
        return self._read(self.root / "macros.json", parse, [])

    def save_macros(self, macros: list[Macro], keep=False):
        """`keep`: leave a copy of the old file as macros.json.bak."""
        path, data = self.root / "macros.json", _json([m.check().to_dict() for m in macros])
        if keep and path not in self.closed and path.exists():
            write_atomic(path.with_name("macros.json.bak"), path.read_bytes())
        self._write(path, data)

    def settings(self) -> dict:
        return self._load("settings.json", dict)

    def save_settings(self, settings: dict):
        self._write(self.root / "settings.json", _json(settings))

    def last_sent(self) -> dict[str, dict]:
        """{part: {"at": time, "value": ...}} with the keys and values of Profile.to_dict(). This is what the app
        sent last. The keyboard may have been changed since, by its Fn keys or by another computer. A part that may
        not have arrived whole has "unsure" in place of "value"."""
        return self._load("last-sent.json", dict)

    def _record(self, key, profile, parts):
        state, values = self.last_sent(), profile.to_dict()
        state.update({part: {"at": int(time.time()), key: values[part]} for part in parts})
        self._write(self.root / "last-sent.json", _json(state))

    def record_sent(self, profile: Profile, *parts: str):
        """`parts` are keys of Profile.to_dict(), such as "lighting" or "macros"."""
        self._record("value", profile, parts)

    def record_unsure(self, profile: Profile, *parts: str):
        """These parts are being sent, or failed: nobody knows what the keyboard holds."""
        self._record("unsure", profile, parts)

    def sent_stamp(self):
        """Changes whenever last-sent.json does; None if there is no such file."""
        try:
            st = os.stat(self.root / "last-sent.json")
        except OSError:
            return None
        return st.st_mtime_ns, st.st_ino, st.st_size

    def last_state(self) -> tuple[Profile, set[str], set[str]]:
        """-> the last sent state with defaults for what was never sent, the parts that were sent, and those that may
        not have arrived. An entry that makes no sense counts as never sent."""
        blank = Profile("Last sent").to_dict()
        found = {"value": {}, "unsure": {}}
        for part, entry in self.last_sent().items():
            key = next((k for k in found if isinstance(entry, dict) and k in entry), None)
            if key and part in blank:
                try:
                    Profile.from_dict({**blank, part: entry[key]})
                except DAMAGED:
                    continue
                # An older version sent mouse codes that do not work, so count those as not arrived.
                old = part in ("base", "fn") and any(bytes.fromhex(b) in core.OLD_MOUSE for b in entry[key].values())
                found["unsure" if old else key][part] = entry[key]
        sent, unsure = found.values()
        return Profile.from_dict({**blank, **sent, **unsure}), set(sent), set(unsure)

    def last_profile(self) -> Profile:
        """The last sent state as a profile, with defaults for what was never sent."""
        return self.last_state()[0]

    # ---- screen clips, stored as they are sent
    def _clip(self, name) -> Path:
        return self.root / "clips" / f"{_file_name(name)}.f98clip"

    def clips(self) -> list[Clip]:
        found = (self._read(p, _parse_clip) for p in sorted((self.root / "clips").glob("*.f98clip")))
        return sorted((c for c in found if c), key=lambda c: c.name.casefold())

    def save_clip(self, name: str, frames: list[bytes], delays: list[int], meta: dict | None = None):
        data, out = core.encode_screen(frames, delays), io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as z:
            z.writestr("clip.json", _json({"name": core.check_name(name), "frames": len(frames), "meta": meta or {}}))
            z.writestr("screen.bin", data)
        self._write(self._clip(name), out.getvalue())

    def load_clip(self, name: str) -> tuple[list[bytes], list[int]]:
        def parse(path):
            with zipfile.ZipFile(path) as z:
                if z.getinfo("screen.bin").file_size > core.MAX_PAGES * core.PAGE:
                    raise ValueError("too many frames")
                return core.decode_screen(z.read("screen.bin"))
        clip = self._read(self._clip(name), parse)
        if clip is None:
            raise ValueError(f"There is no clip called {name!r}.")
        return clip

    def delete_clip(self, name: str):
        self._clip(name).unlink(missing_ok=True)


def _parse_profile(path: Path) -> Profile:
    return Profile.from_dict(json.loads(path.read_text("utf-8")))


def _parse_clip(path: Path) -> Clip:
    with zipfile.ZipFile(path) as z:
        d = json.loads(z.read("clip.json"))
        return Clip(core.check_name(d["name"]), int(d["frames"]), dict(d["meta"]))
