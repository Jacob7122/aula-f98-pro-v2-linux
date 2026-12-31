# SPDX-License-Identifier: GPL-2.0-or-later
# make test    everything, in about a minute
# make size    code, RAM and stack on a Cortex-M0 (needs clang and ld.lld)
CC     ?= cc
B      := build
WARN   := -std=c11 -Wall -Wextra -Werror
SAN    := -O1 -g -fsanitize=address,undefined -fno-sanitize-recover=all
M0     := clang --target=thumbv6m-none-eabi -mcpu=cortex-m0 -I../tools/m0 $(WARN) -Os -ffreestanding \
          -ffunction-sections -fdata-sections -fstack-usage -DF98_W=240 -DF98_H=135
HDR    := $(wildcard *.h tests/*.h)
# For the size report only; a port has to choose its own.
REGION := -DF98_SLOTS_START=0x400000 -DF98_SLOTS_SIZE=0x400000

.PHONY: test size clean
.DELETE_ON_ERROR:
test: $(B)/test_slots $(B)/m0sim $(B)/m0.elf
	@! $(M0) -fsyntax-only f98_slots_hal.c 2>/dev/null || { echo "f98_slots_hal.c must not build without a region"; exit 1; }
	python3 tests/run.py

$(B):
	mkdir -p $@
$(B)/test_slots: tests/test_slots.c f98a.c f98_slots.c $(HDR) | $(B)
	$(CC) $(WARN) $(SAN) -DF98A_TEST $(filter %.c,$^) -o $@
$(B)/m0sim: tests/m0sim.c | $(B)
	$(CC) $(WARN) -O2 $< -o $@
$(B)/%.m0.o: %.c $(HDR) | $(B)
	$(M0) $(REGION) -c $< -o $@
$(B)/%.m0.o: tests/%.c $(HDR) | $(B)
	$(M0) -c $< -o $@
$(B)/m0.elf: $(B)/f98a.m0.o $(B)/f98_slots.m0.o $(B)/m0_main.m0.o tests/m0.ld
	ld.lld -T tests/m0.ld --gc-sections $(filter %.o,$^) -o $@

size: $(B)/f98a.m0.o $(B)/f98_slots.m0.o $(B)/f98_slots_hal.m0.o
	llvm-size -t $^
	@echo "Stack of each function:"
	@cat $(^:.o=.su) | awk -F'\t' '{n=split($$1,a,":"); print $$2, a[n]}' | sort -rn | head -6

clean:
	rm -rf $(B)
