# SPDX-License-Identifier: GPL-2.0-or-later
# make          build our part of the patch, all variants (needs clang and ld.lld)
# make test     patch the owner's image and test it in the emulator
#               (needs cc, Python with NumPy and Pillow, and IMAGE)
# Nothing here can write to a keyboard.
# make MODEL=first ...   the same for the first F98 Pro (USB name AULA-F98Pro), firmware 1.07
# make MODEL=first-1.20 ...   the same for its firmware 1.20
MODEL  ?= v2
ifeq ($(MODEL),first)
OUT    ?= $(HOME)/.cache/f98-v1-study/patch
IMAGE  ?= $(HOME)/.cache/f98-v1-study/first-CAFE.bin
LOW    := 0x20002518
MDEF   := -DSTOCK_FIRST
else ifeq ($(MODEL),first-1.20)
OUT    ?= $(HOME)/.cache/f98-v1-study/patch-1.20
IMAGE  ?= $(HOME)/.cache/f98-v1-study/first-4ACA.bin
LOW    := 0x20002790
MDEF   := -DSTOCK_FIRST_120
else
OUT    ?= $(HOME)/.cache/f98-firmware-study/patch
IMAGE  ?= $(HOME)/.cache/f98-firmware-study/stock-59DF.bin
LOW    := 0x20002790
MDEF   :=
endif
ROWS   ?= 2
B      := $(OUT)/build
# The -auto builds open by themselves; f98os-auto is the one to use.
VARS   := square f98os hang crash f98os-auto hang-auto crash-auto
CORE   := $(filter-out ../core/f98_font_data.c,$(wildcard ../core/*.c)) ../core/f98_font_data.c
CC_M0  := clang --target=thumbv6m-none-eabi -mcpu=cortex-m0
FLAGS  := -std=c11 -Os -ffreestanding -ffunction-sections -fdata-sections -fstack-usage -Wall -Wextra -Werror \
          -Isrc -Isrc/include -I../core -DF98_W=240 -DF98_H=135 -DF98_STRIP_ROWS=$(ROWS) -DF98_PONG_MODES=3 $(MDEF)
HDR    := $(wildcard src/*.h src/settings.c src/include/*.h ../core/*.h) Makefile src/patch.ld

SRC_square := src/hook.c src/app_square.c
SRC_hang   := $(SRC_square)
SRC_crash  := $(SRC_square)
SRC_f98os  := src/hook.c src/app_f98os.c src/settings.c $(CORE)
SRC_f98os-auto := $(SRC_f98os)
SRC_hang-auto  := $(SRC_square)
SRC_crash-auto := $(SRC_square)
DEF_hang   := -DPATCH_HANG
DEF_crash  := -DPATCH_CRASH
DEF_f98os-auto := -DPATCH_AUTO
DEF_hang-auto  := -DPATCH_HANG -DPATCH_AUTO
DEF_crash-auto := -DPATCH_CRASH -DPATCH_AUTO

.PHONY: all test
.DELETE_ON_ERROR:
all: $(VARS:%=$(B)/%.elf)

define variant
$(B)/$(1).elf: $(SRC_$(1)) src/hook.S src/rt.c $(HDR)
	@mkdir -p $(B)/$(1)
	@for f in $(SRC_$(1)); do $(CC_M0) $(FLAGS) $(DEF_$(1)) -c $$$$f -o $(B)/$(1)/$$$$(basename $$$$f .c).o || exit 1; done
	@$(CC_M0) $(FLAGS) -fno-builtin -c src/rt.c -o $(B)/$(1)/rt.o
	@$(CC_M0) $(MDEF) -c src/hook.S -o $(B)/$(1)/hook_asm.o
	@sed 's/0x20002790/$(LOW)/' src/patch.ld > $(B)/$(1)/patch.ld
	@ld.lld --gc-sections --defsym=STACK_SIZE=2048 -T $(B)/$(1)/patch.ld $(patsubst %.c,$(B)/$(1)/%.o,$(notdir $(SRC_$(1)))) $(B)/$(1)/rt.o $(B)/$(1)/hook_asm.o -o $$@
	@llvm-size $$@ | tail -1
endef
$(foreach v,$(VARS),$(eval $(call variant,$(v))))

test: all
	python3 tests/test_patch.py $(IMAGE) $(OUT)
