# SPDX-License-Identifier: GPL-2.0-or-later
#
# How much of the board is switched on. Go up one at a time (PORTING.md step 10).
#   1 keys and USB   2 + lighting   3 + knob   4 + screen   5 + radio and battery
F98_STAGE ?= 1
OPT_DEFS += -DF98_STAGE=$(F98_STAGE)

# config.h compares this with the hash in f98_generated.h, so that a changed board
# description cannot be combined with old generated files.
OPT_DEFS += -DF98_BOARD_HASH=0x$(shell sha256sum $(KEYBOARD_PATH_1)/board_unknowns.h | cut -c1-8)

ifeq ($(filter $(F98_STAGE),2 3 4 5),)
    RGB_MATRIX_ENABLE = no
else
    RGB_MATRIX_CUSTOM_KB = yes
endif
ifeq ($(filter $(F98_STAGE),3 4 5),)
    ENCODER_ENABLE = no
endif
# Key events can be watched with `qmk console` until everything works.
ifneq ($(F98_STAGE),5)
    CONSOLE_ENABLE = yes
endif

BLUETOOTH_ENABLE = yes
BLUETOOTH_DRIVER = custom

SRC += f98_light.c f98_lcd.c f98_radio.c f98_clock.c

# F98 OS; build.sh copies the needed parts of firmware/core, slots and link here.
VPATH += $(KEYBOARD_PATH_1)/core $(KEYBOARD_PATH_1)/slots $(KEYBOARD_PATH_1)/link
SRC += $(patsubst $(KEYBOARD_PATH_1)/%,%,$(wildcard $(foreach d,core slots link,$(KEYBOARD_PATH_1)/$(d)/*.c)))
