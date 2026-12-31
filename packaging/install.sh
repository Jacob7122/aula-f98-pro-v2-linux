#!/bin/sh
# Installs F98 Control for the current user only. No root. Run again to update.
# Remove it with uninstall.sh, which is also copied to ~/.local/lib/f98-control.
set -eu
[ "$(id -u)" -ne 0 ] || { echo "Run this as your normal user, not as root." >&2; exit 1; }
SRC=$(cd "$(dirname "$0")/.." && pwd)
DATA=${XDG_DATA_HOME:-$HOME/.local/share}
LIB=$HOME/.local/lib/f98-control
BIN=$HOME/.local/bin/f98-control

[ -f "$SRC/f98control/__main__.py" ] || { echo "f98control/__main__.py is missing from $SRC." >&2; exit 1; }
python3 -c 'import sys; assert sys.version_info >= (3, 11); import PySide6.QtWidgets, PIL, numpy' 2>/dev/null || {
    echo "Needs Python 3.11 or newer with PySide6, Pillow and NumPy." >&2
    echo "On Arch: sudo pacman -S pyside6 python-pillow python-numpy" >&2
    exit 1
}

rm -rf "$LIB.new"
mkdir -p "$LIB.new" "$HOME/.local/bin" "$DATA/applications"
cp -r "$SRC/f98control" "$LIB.new/"
cp "$SRC/LICENSE" "$SRC/packaging/THIRD_PARTY.md" "$SRC/packaging/70-aula-f98pro-v2.rules" "$SRC/packaging/uninstall.sh" "$LIB.new/"
find "$LIB.new" -name __pycache__ -type d -prune -exec rm -rf {} +
cat > "$LIB.new/run.py" <<'PY'
import sys

from f98control.__main__ import main

sys.exit(main())
PY
rm -rf "$LIB"
mv "$LIB.new" "$LIB"

for png in "$SRC"/assets/icons/f98-control-*.png; do
    n=${png##*-}; n=${n%.png}
    mkdir -p "$DATA/icons/hicolor/${n}x$n/apps"
    cp "$png" "$DATA/icons/hicolor/${n}x$n/apps/f98-control.png"
done
mkdir -p "$DATA/icons/hicolor/scalable/apps"
cp "$SRC/assets/f98-control.svg" "$DATA/icons/hicolor/scalable/apps/f98-control.svg"

python3 - "$SRC/packaging/f98-control.desktop" "$DATA/applications/f98-control.desktop" "$BIN" "$LIB/run.py" <<'PY'
import re, shlex, sys
template, entry, bin_, run = sys.argv[1:]
with open(bin_, "w") as f:
    f.write(f'#!/bin/sh\nexec python3 {shlex.quote(run)} "$@"\n')
# Exec quoting from the desktop entry specification: quote, then escape backslashes again for the file itself
quoted = '"' + re.sub(r'(["`$\\])', r"\\\1", bin_).replace("\\", "\\\\").replace("%", "%%") + '"'
with open(template) as f:
    text = f.read().replace("@BIN@", quoted)
with open(entry, "w") as f:
    f.write(text)
PY
chmod 755 "$BIN" "$LIB/uninstall.sh"
if command -v update-desktop-database >/dev/null 2>&1; then update-desktop-database -q "$DATA/applications" || true; fi

echo "Installed. Start F98 Control from the menu, or run $BIN"
if ! cmp -s "$LIB/70-aula-f98pro-v2.rules" /etc/udev/rules.d/70-aula-f98pro-v2.rules; then
    echo
    echo "The keyboard also needs the current permission rule, once:"
    echo "  sudo install -m644 '$LIB/70-aula-f98pro-v2.rules' /etc/udev/rules.d/"
    echo "  sudo udevadm control --reload"
    echo "Then unplug the keyboard and plug it back in."
fi
