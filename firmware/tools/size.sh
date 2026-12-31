#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-or-later
# Build the core for a Cortex-M0 with -Os, link it against empty hardware
# functions, and report what the core itself needs. Usage: size.sh 240x135
set -e
cd "$(dirname "$0")/.."
size=${1:-240x135}
out=build/m0-$size
mkdir -p "$out"
rm -f "$out"/*.o "$out"/*.su
flags="-std=c11 -Os -ffreestanding -ffunction-sections -fdata-sections -fstack-usage
  -Wall -Wextra -Werror -DF98_W=${size%x*} -DF98_H=${size#*x}"

if command -v arm-none-eabi-gcc >/dev/null; then
    cc="arm-none-eabi-gcc -mcpu=cortex-m0 -mthumb"
    link="arm-none-eabi-gcc -mcpu=cortex-m0 -mthumb -nostartfiles -Wl,--gc-sections -Wl,-e,port_main"
    libs="-lgcc" sz=arm-none-eabi-size
else
    cc="clang --target=thumbv6m-none-eabi -mcpu=cortex-m0 -Itools/m0"
    link="ld.lld --gc-sections -e port_main"
    libs= sz=llvm-size
fi
for f in core/*.c tools/m0/port.c; do
    $cc $flags -c "$f" -o "$out/$(basename "$f" .c).o"
done
$link "$out"/*.o $libs -o "$out/f98os.elf"

echo "== $size, $cc"
$sz -t "$out"/f98_*.o
echo "Linked (unused parts removed; includes a few hundred bytes of port and arithmetic helpers):"
$sz "$out/f98os.elf"
echo "Largest stack frames:"
cat "$out"/f98_*.su | awk -F'\t' '{n=split($1,a,":"); print $2, a[n]}' | sort -rn | head -4
