#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-or-later
# F98 OS on an AULA F98 Pro V2, or with --first on the first F98 Pro, step by step. Read INSTALL.md first.
# --first-1.20 does the same on AULA's firmware 1.20 for the first F98 Pro.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
ME=$0
DATA=${XDG_DATA_HOME:-$HOME/.local/share}
if [ "${1:-}" = --first ]; then
    shift
    ME="$0 --first"
    MODEL=first
    PRODUCT='AULA-F98Pro'
    WORK=${F98_WORK:-$DATA/f98-os-first}
    URL='https://cdn.shopify.com/s/files/1/0695/6987/1965/files/AULA_F98Pro_Software.exe?v=1756176508'
    DRIVER=$WORK/AULA_F98Pro_Software.exe
    MB=6.8
    ELF=$HERE/patch/prebuilt/f98os-first-auto.elf
elif [ "${1:-}" = --first-1.20 ]; then
    shift
    ME="$0 --first-1.20"
    MODEL=first-1.20
    PRODUCT='AULA-F98Pro'
    WORK=${F98_WORK:-$DATA/f98-os-first-1.20}
    URL='https://cdn.shopify.com/s/files/1/0564/2289/1591/files/WOMIER_M87_Pro_Driver.exe'
    DRIVER=$WORK/WOMIER_M87_Pro_Driver.exe
    MB=6.7
    ELF=$HERE/patch/prebuilt/f98os-first-1.20-auto.elf
else
    MODEL=v2
    PRODUCT='AULA-F98Pro V2'
    WORK=${F98_WORK:-$DATA/f98-os}
    URL='https://cdn2.aulacn.com/apps/keyboard/AULA-F98Pro%20V2-1.0.0.0.exe'
    DRIVER=$WORK/AULA-F98Pro-V2-1.0.0.0.exe
    MB=32
    ELF=$HERE/patch/prebuilt/f98os-auto.elf
fi
STOCK=$WORK/stock.bin
NEW=$WORK/f98os.bin

usage() {
    cat <<TXT
Usage: firmware/flash.sh STEP            for the F98 Pro V2
       firmware/flash.sh --first STEP    for the first F98 Pro (EXPERIMENTAL, see INSTALL.md)
       firmware/flash.sh --first-1.20 STEP    for the first F98 Pro on AULA's firmware 1.20 (EXPERIMENTAL)

  prepare [DRIVER.exe]  get AULA's firmware out of the Windows driver and add F98 OS to it
                        (downloads the driver, $MB MB, unless you give a copy)
  plan                  show what a flash would do; sends nothing
  check                 ask the keyboard's chip who it is; writes nothing
  flash                 write F98 OS to the keyboard
  restore               write AULA's original firmware back
  downgrade             the same as restore; for a keyboard with another firmware version, to try
                        AULA's known one without F98 OS. There is no way back to yours
  rescue                the same for a keyboard stuck after a broken-off flash

Files are kept in $WORK
TXT
}
need() { [ -f "$1" ] || { echo "Run '$ME prepare' first." >&2; exit 1; }; }
# In our folder, because the tools leave their log in the current one
root() { cd "$WORK" && sudo python3 "$@"; }
# Many keyboards share this USB ID, so the name decides. None plugged in is fine here.
right_keyboard() {
    for d in /sys/bus/usb/devices/*; do
        [ -f "$d/idVendor" ] && [ -f "$d/idProduct" ] || continue
        [ "$(cat "$d/idVendor"):$(cat "$d/idProduct")" = 0c45:800a ] || continue
        name=$(cat "$d/product" 2>/dev/null) || name=
        [ "$name" != "$PRODUCT" ] || continue
        case $name in
        'AULA-F98Pro') echo "This is AULA-F98Pro: use --first ('$0 --first prepare')." ;;
        'AULA-F98Pro V2') echo "This is AULA-F98Pro V2: leave out --first ('$0 prepare')." ;;
        *) echo "This is ${name:-a keyboard without a name}: not supported." ;;
        esac >&2
        echo "Nothing was prepared." >&2
        exit 1
    done
}

[ "$(id -u)" -ne 0 ] || { echo "Run this as your normal user. It calls sudo where needed." >&2; exit 1; }
case ${1:-} in
prepare)
    right_keyboard
    mkdir -p "$WORK"
    if [ ! -f "$STOCK" ]; then
        if [ -n "${2:-}" ]; then
            DRIVER=$2
        elif [ ! -f "$DRIVER" ]; then
            echo "Downloading the driver ($MB MB). It is only read, never run:"
            echo "  $URL"
            curl -fL --retry 3 -o "$DRIVER.part" "$URL"
            mv "$DRIVER.part" "$DRIVER"
        fi
        python3 "$HERE/tools/get_stock.py" "$DRIVER" "$STOCK" "$MODEL"
    fi
    rm -f "$NEW"
    python3 "$HERE/patch/f98patch.py" "$STOCK" "${F98_ELF:-$ELF}" "$NEW"
    echo
    echo "Ready. Next: '$ME check', then '$ME flash'."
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
    if [ "$MODEL" = first ]; then
        echo "WARNING: this has been done on only one real first F98 Pro. It had firmware 1.25, and"
        echo "its knob and screen did not work with F98 OS, because 1.07 does not fit its board. AULA's plain 1.20"
        echo "(--first-1.20) brought them back. It could break the keyboard for good."
        echo
    elif [ "$MODEL" = first-1.20 ]; then
        echo "WARNING: F98 OS on 1.20 has been written to only one real first F98 Pro. It works there."
        echo "Yours may have other parts inside. It could break the keyboard for good."
        echo
    fi
    root "$HERE/tools/f98flash.py" --official "$STOCK" "$NEW"
    ;;
restore|downgrade)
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
