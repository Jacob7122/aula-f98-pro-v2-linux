#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-or-later
#
#   ./build.sh            what is missing for a build
#   ./build.sh check      compiler and logic checks; need only clang and python3
#   ./build.sh build N    build stage N (1-5, see PORTING.md step 10)
#
# Installs nothing, downloads nothing and never touches a keyboard. QMK's folder is
# $QMK_HOME, or ~/qmk_firmware.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
firmware=$(dirname "$here")
kb=$here/qmk/f98prov2
qmk=${QMK_HOME:-$HOME/qmk_firmware}

# QMK with SN32F290 support is not in the main QMK project. This fork is pinned to
# the commit that the port was written against.
fork=https://github.com/fpb/qmk_firmware
commit=2ba355b9727ef487d78e8096324edd858906c32c
patch=keyboards/a_jazz/ak820pro/hardware_pwm.diff
sn32=lib/chibios-contrib/os/hal/ports/SN32/LLD/SN32F2xx

missing=0
lacks() { # what, how to fix it
    printf 'MISSING  %s\n' "$1"
    shift
    printf '         %s\n' "$@"
    missing=$((missing + 1))
}

prerequisites() {
    command -v python3 >/dev/null || lacks "python3" "Install it with your package manager."
    command -v clang >/dev/null || command -v gcc >/dev/null || lacks "a C preprocessor" "Install clang or gcc."
    command -v arm-none-eabi-gcc >/dev/null ||
        lacks "arm-none-eabi-gcc, the ARM compiler" "Arch/CachyOS packages: arm-none-eabi-gcc arm-none-eabi-newlib"
    command -v qmk >/dev/null || lacks "qmk, QMK's command line tool" "Arch/CachyOS package: qmk"

    if [ ! -f "$qmk/quantum/quantum.h" ]; then
        lacks "the QMK source with SN32F299 support in $qmk" \
            "git clone $fork $qmk" "cd $qmk && git checkout $commit" "make git-submodule"
    else
        [ "$(git -C "$qmk" rev-parse HEAD 2>/dev/null)" = "$commit" ] ||
            lacks "the right QMK version in $qmk" "cd $qmk && git checkout $commit && make git-submodule"
        if [ ! -d "$qmk/$sn32" ]; then
            lacks "QMK's submodules" "cd $qmk && make git-submodule"
        elif ! grep -q PWMD0 "$qmk/$sn32/CT/hal_pwm_lld.c"; then
            lacks "the PWM patch for the LED columns" "cd $qmk/lib/chibios-contrib && git apply ../../$patch"
        fi
    fi

    local generated out
    generated=$(mktemp -d)
    if ! out=$(python3 "$here/tools/gen_keyboard.py" "$kb/board_unknowns.h" "$kb/keyboard.json.in" "$generated" 2>&1); then
        lacks "facts about the circuit board (PORTING.md says how to find them)" "$kb/board_unknowns.h"
        printf '%s\n' "$out" | sed 's/^/         /'
    fi
    rm -rf "$generated"

    if [ $missing -gt 0 ]; then
        printf '\nNo image can be built yet: %d thing(s) missing.\n' $missing
        return 1
    fi
    echo "Everything needed for a build is here."
}

build() {
    local stage=$1 target=$qmk/keyboards/aula/f98prov2
    case $stage in [1-5]) ;; *) echo "The stage is a number from 1 to 5."; exit 2 ;; esac
    prerequisites || exit 1

    if [ -e "$target" ] && [ ! -e "$target/.staged" ]; then
        echo "$target exists and was not made by this script; move it away first."
        exit 1
    fi
    rm -rf "$target" "$qmk/.build/obj_aula_f98prov2_default"
    mkdir -p "$target"
    touch "$target/.staged"
    cp -r "$kb/." "$target/"
    rm "$target/keyboard.json.in"
    mkdir "$target/core" "$target/slots" "$target/link"
    cp "$firmware"/core/*.[ch] "$target/core/"
    cp "$firmware"/slots/f98a.[ch] "$firmware"/slots/f98_slots*.h "$target/slots/"
    cp "$firmware"/link/f98_link.[ch] "$target/link/"
    # Pictures only once the board description says where they may be stored.
    if grep -Eq '^[[:space:]]*#[[:space:]]*define[[:space:]]+F98_SLOTS_START' "$kb/board_unknowns.h"; then
        cp "$firmware"/slots/f98_slots*.c "$target/slots/"
    fi
    python3 "$here/tools/gen_keyboard.py" "$kb/board_unknowns.h" "$kb/keyboard.json.in" "$target"

    (cd "$qmk" && qmk compile -kb aula/f98prov2 -km default -e F98_STAGE="$stage")
    echo
    echo "Stage $stage. Before flashing, read PORTING.md step 10."
    sha256sum "$qmk/.build/aula_f98prov2_default.bin"
}

case ${1:-} in
"") prerequisites ;;
check) exec "$here/check/check.sh" ;;
build) build "${2:-}" ;;
*) sed -n '3,10s/^# \{0,1\}//p' "$0"; exit 2 ;;
esac
