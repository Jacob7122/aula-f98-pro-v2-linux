#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Everything about the port that can be checked without QMK, an ARM toolchain or a
# keyboard. Nothing is linked for ARM, so no firmware image can come out of this.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
port=$(dirname "$here")
core=$(dirname "$port")/core
slots=$(dirname "$port")/slots
link=$(dirname "$port")/link
kb=$port/qmk/f98prov2
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
command -v clang >/dev/null || { echo "clang is needed for these checks"; exit 1; }
warn=(-Wall -Wextra -Wno-unused-parameter -Werror)

echo "1. board_unknowns.h as it is"
if python3 "$port/tools/gen_keyboard.py" "$kb/board_unknowns.h" "$kb/keyboard.json.in" "$tmp" >/dev/null 2>"$tmp/open"; then
    echo "   filled in: no unknowns left"
else
    [ ! -e "$tmp/keyboard.json" ]
    echo "   blocks the build, $(grep -c 'UNKNOWN' "$tmp/open") groups are open"
fi

echo "2. Generator with invented values"
python3 "$port/tools/gen_keyboard.py" "$here/fake_board.h" "$kb/keyboard.json.in" "$tmp"
python3 "$here/test_gen.py" "$tmp" > "$tmp/layout.h"

board() { echo "-DF98_BOARD_HASH=0x$(sha256sum "$1" | cut -c1-8)"; } # as in rules.mk
hash=$(board "$here/fake_board.h")
mkdir "$tmp/kb"
cp "$here/fake_board.h" "$tmp/kb/board_unknowns.h"
if command -v make >/dev/null; then
    make -s -f - print <<<"KEYBOARD_PATH_1 = $tmp/kb
include $kb/rules.mk
print: ; @echo \$(OPT_DEFS)" | grep -qw -- "$hash" || { echo "   rules.mk computes another hash"; exit 1; }
fi
# The board description changes after the generator has run, here to an LED on the BOOT pin.
changed=$tmp/changed_board.h
sed -e 's/{ B0, B1/{ B3, B1/' -e "s#\.\./qmk#$port/qmk#" "$here/fake_board.h" > "$changed"
stale() { clang -fsyntax-only -DF98_STAGE=1 "$@" -include "$changed" -I"$tmp" -I"$kb" -I"$core" -I"$slots" -I"$link" \
    -idirafter "$here/include" "$kb/f98prov2.c" 2>&1; }
for flag in -DF98_NOTHING "$(board "$changed")"; do
    if out=$(stale "$flag"); then echo "   an old f98_generated.h was accepted"; exit 1; fi
    grep -q 'was not made from this board_unknowns.h' <<<"$out"
done
stale "$hash" >/dev/null # and that is the only thing wrong with it

region=(-DF98_SLOTS_START=0x100000 -DF98_SLOTS_SIZE=0x40000) # invented as well

echo "3. Compile for Cortex-M0, with stand-in headers"
if clang --print-targets | grep -qw arm; then
    arm=(clang --target=thumbv6m-none-eabi -mcpu=cortex-m0 -Os -std=gnu11 -ffunction-sections -ffreestanding
         "$hash" "${warn[@]}" -I"$tmp" -I"$kb" -I"$core" -I"$slots" -I"$link" -isystem "$here/include")
    for stage in 1 2 3 4 5; do
        mkdir -p "$tmp/$stage"
        on=(-DF98_STAGE=$stage)
        [ $stage -ge 3 ] && on+=(-DENCODER_ENABLE)
        for f in "$kb"/*.c "$here/effects.c"; do
            "${arm[@]}" "${on[@]}" -include "$here/fake_board.h" -c "$f" -o "$tmp/$stage/$(basename "$f" .c).o"
        done
        "${arm[@]}" "${on[@]}" -include "$here/fake_board.h" -DQMK_KEYBOARD_H='"layout.h"' \
            -c "$kb/keymaps/default/keymap.c" -o "$tmp/$stage/keymap.o"
    done
    mkdir "$tmp/core"
    for f in "$core"/*.c; do
        "${arm[@]}" -DF98_STAGE=5 -include "$here/fake_board.h" -include "$kb/config.h" -c "$f" -o "$tmp/core/$(basename "$f" .c).o"
    done
    # The link as it is now, and with a place for pictures; the port must fit both.
    mkdir "$tmp/link" "$tmp/pictures"
    for f in "$link/f98_link.c" "$slots/f98a.c"; do
        "${arm[@]}" -DF98_STAGE=5 -include "$here/fake_board.h" -include "$kb/config.h" -c "$f" -o "$tmp/link/$(basename "$f" .c).o"
    done
    for f in "$link/f98_link.c" "$slots"/{f98a,f98_slots,f98_slots_hal}.c; do
        "${arm[@]}" "${region[@]}" -DF98_STAGE=5 -include "$here/fake_board.h" -include "$kb/config.h" \
            -c "$f" -o "$tmp/pictures/$(basename "$f" .c).o"
    done
    "${arm[@]}" "${region[@]}" -DF98_STAGE=5 -DENCODER_ENABLE -include "$here/fake_board.h" -c "$kb/f98prov2.c" -o "$tmp/with.o"
    if command -v llvm-size >/dev/null; then
        for part in 5 core link pictures; do
            llvm-size "$tmp/$part"/*.o | awk -v p="$part" 'NR > 1 { t += $1 + $2; r += $2 + $3 }
                END { printf "   %-8s %6d bytes flash, %5d bytes static RAM\n", p == 5 ? "port" : p, t, r }'
        done
    fi
else
    echo "   skipped: this clang has no ARM target"
fi

echo "4. Run port and core on this PC"
run() { # name, more flags and files
    local name=$1
    shift
    clang -std=gnu11 -g -fsanitize=address,undefined -fno-sanitize-recover=all "$hash" "${warn[@]}" -DF98_STAGE=5 -DENCODER_ENABLE \
        -include "$here/fake_board.h" -include "$kb/config.h" -I"$tmp" -I"$kb" -I"$core" -I"$slots" -I"$link" \
        -idirafter "$here/include" "$kb"/*.c "$core"/*.c "$link/f98_link.c" "$slots/f98a.c" "$here/test_port.c" "$@" -o "$tmp/$name"
    "$tmp/$name"
}
run test_port
run test_port_pictures "${region[@]}" "$slots"/{f98_slots,f98_slots_hal}.c
