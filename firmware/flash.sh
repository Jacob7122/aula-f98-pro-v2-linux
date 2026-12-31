#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-or-later
# F98 OS on an AULA F98 Pro V2, step by step. Read INSTALL.md first.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
WORK=${F98_WORK:-${XDG_DATA_HOME:-$HOME/.local/share}/f98-os}
URL='https://cdn2.aulacn.com/apps/keyboard/AULA-F98Pro%20V2-1.0.0.0.exe'
DRIVER=$WORK/AULA-F98Pro-V2-1.0.0.0.exe
STOCK=$WORK/stock.bin
NEW=$WORK/f98os.bin

usage() {
    cat <<TXT
Usage: firmware/flash.sh STEP

  prepare [DRIVER.exe]  get AULA's firmware out of their Windows driver and add F98 OS to it
                        (downloads the driver, 32 MB, unless you give a copy)
  plan                  show what a flash would do; sends nothing
  check                 ask the keyboard's chip who it is; writes nothing
  flash                 write F98 OS to the keyboard
  restore               write AULA's original firmware back
  rescue                the same for a keyboard stuck after a broken-off flash

Files are kept in $WORK
TXT
}
need() { [ -f "$1" ] || { echo "Run '$0 prepare' first." >&2; exit 1; }; }
# In our folder, because the tools leave their log in the current one
root() { cd "$WORK" && sudo python3 "$@"; }

[ "$(id -u)" -ne 0 ] || { echo "Run this as your normal user. It calls sudo where needed." >&2; exit 1; }
case ${1:-} in
prepare)
    mkdir -p "$WORK"
    if [ ! -f "$STOCK" ]; then
        if [ -n "${2:-}" ]; then
            DRIVER=$2
        elif [ ! -f "$DRIVER" ]; then
            echo "Downloading AULA's driver (32 MB). It is only read, never run:"
            echo "  $URL"
            curl -fL --retry 3 -o "$DRIVER.part" "$URL"
            mv "$DRIVER.part" "$DRIVER"
        fi
        python3 "$HERE/tools/get_stock.py" "$DRIVER" "$STOCK"
    fi
    rm -f "$NEW"
    python3 "$HERE/patch/f98patch.py" "$STOCK" "${F98_ELF:-$HERE/patch/prebuilt/f98os-auto.elf}" "$NEW"
    echo
    echo "Ready. Next: '$0 check', then '$0 flash'."
    ;;
plan)
    need "$NEW"
    python3 "$HERE/tools/f98flash.py" --official "$STOCK" "$NEW" --plan
    ;;
check)
    mkdir -p "$WORK"
    root "$HERE/tools/dry_visit.py"
    ;;
flash)
    need "$NEW"
    root "$HERE/tools/f98flash.py" --official "$STOCK" "$NEW"
    ;;
restore)
    need "$STOCK"
    root "$HERE/tools/f98flash.py" --official "$STOCK"
    ;;
rescue)
    need "$STOCK"
    root "$HERE/tools/f98flash.py" --official "$STOCK" --rescue
    ;;
-h|--help) usage ;;
*) usage >&2; exit 2 ;;
esac
