# SPDX-License-Identifier: GPL-2.0-or-later
# make            simulator and headless runner, both screen sizes
# make test       tests with sanitizers, both sizes
# make shots      screenshots of every screen and theme, into build/shots
# make size       size for a Cortex-M0 (needs clang and ld.lld, or arm-none-eabi-gcc)
CC      ?= cc
CFLAGS  ?= -O2 -g
SIZES   := 240x135 128x128
B       := build
WARN    := -std=c11 -Wall -Wextra -Werror
CORE    := $(wildcard core/*.c)
SLOTS   := slots/f98a.c slots/f98_slots.c slots/sim_slots.c
HDR     := $(wildcard core/*.h sim/*.h tests/*.h slots/*.h)
SAN     := -fsanitize=address,undefined -fno-sanitize-recover=all -O1 -g
SDL     := $(shell pkg-config --cflags --libs sdl2 2>/dev/null)
dims     = -DF98_W=$(word 1,$(subst x, ,$(1))) -DF98_H=$(word 2,$(subst x, ,$(1)))

.PHONY: all test $(SIZES:%=run-%) shots size fonts clean
.DELETE_ON_ERROR:
all: $(SIZES:%=$(B)/f98sim-%) $(SIZES:%=$(B)/f98headless-%)

$(B):
	mkdir -p $@

$(B)/f98sim-%: $(CORE) $(SLOTS) sim/sim_hal.c sim/sim_sdl.c $(HDR) | $(B)
	@test -n "$(SDL)" || { echo "SDL2 development files are missing"; exit 1; }
	$(CC) $(WARN) $(CFLAGS) $(call dims,$*) $(filter %.c,$^) $(SDL) -o $@

$(B)/f98headless-%: $(CORE) $(SLOTS) sim/sim_hal.c sim/headless.c $(HDR) | $(B)
	$(CC) $(WARN) $(CFLAGS) -DF98_TEST $(call dims,$*) $(filter %.c,$^) -o $@

$(B)/test-%: $(CORE) $(SLOTS) sim/sim_hal.c tests/test_core.c $(HDR) | $(B)
	$(CC) $(WARN) $(SAN) -DF98_TEST $(call dims,$*) $(filter %.c,$^) -lm -o $@

test: $(SIZES:%=run-%)

$(SIZES:%=run-%): run-%: $(B)/test-%
	@./$< > $<.log 2>&1; r=$$?; echo "== $<"; cat $<.log; exit $$r

shots: $(SIZES:%=$(B)/f98headless-%)
	@for s in $(SIZES); do mkdir -p $(B)/shots/$$s; \
	  $(B)/f98headless-$$s -o $(B)/shots/$$s sim/screens.txt || exit 1; done
	@echo "Screenshots are in $(B)/shots"

size:
	@for s in $(SIZES); do sh tools/size.sh $$s || exit 1; done

fonts:
	python3 tools/gen_fonts.py

clean:
	rm -rf $(B)
