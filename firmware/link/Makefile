# SPDX-License-Identifier: GPL-2.0-or-later
# make test    hostile and broken reports, with sanitizers; tests/test_f98os.py of the
#              desktop app then talks to build/cable over a bad cable
# make size    code, RAM and stack on a Cortex-M0 (needs clang)
CC     ?= cc
B      := build
WARN   := -std=c11 -Wall -Wextra -Werror
SAN    := -O1 -g -fsanitize=address,undefined -fno-sanitize-recover=all
# Small, so that slots collide and fill up; at 0, an address like any other.
REGION := -DF98_SLOTS_START=0 -DF98_SLOTS_SIZE=0x40000
# For the cable: room for a clip of 500 KB beside the one it replaces.
LARGE  := -DF98_SLOTS_START=0x100000 -DF98_SLOTS_SIZE=0x200000
M0     := clang --target=thumbv6m-none-eabi -mcpu=cortex-m0 -I../tools/m0 $(WARN) -Os -ffreestanding \
          -ffunction-sections -fdata-sections -fstack-usage
SRC    := f98_link.c ../slots/f98a.c ../slots/f98_slots.c ../slots/f98_slots_hal.c $(wildcard ../core/*.c)
HDR    := f98_link.h tests/board.h $(wildcard ../slots/*.h ../core/*.h)
SEEDS  := 1 2 3 4 5 6 7 8

.PHONY: test cable size clean
.DELETE_ON_ERROR:
test: $(SEEDS:%=run-%) cable
run-%: $(B)/test_link
	$< $* 100000
cable: $(B)/cable

$(B):
	mkdir -p $@
$(B)/test_link: tests/test_link.c $(SRC) $(HDR) | $(B)
	$(CC) $(WARN) $(SAN) $(REGION) $(filter %.c,$^) -o $@
$(B)/cable: tests/cable.c $(SRC) $(HDR) | $(B)
	$(CC) $(WARN) $(SAN) $(LARGE) $(filter %.c,$^) -o $@

size: | $(B)
	@$(M0) -c f98_link.c -o $(B)/link-time.m0.o
	@$(M0) $(REGION) -c f98_link.c -o $(B)/link-pictures.m0.o
	@llvm-size $(B)/link-time.m0.o $(B)/link-pictures.m0.o
	@echo "Stack of each function:"
	@awk -F'\t' '{n=split($$1,a,":"); print $$2, a[n]}' $(B)/link-pictures.m0.su | sort -rn | head -5

clean:
	rm -rf $(B)
