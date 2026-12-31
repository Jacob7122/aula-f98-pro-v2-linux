# F98 link, version 1.0

How a computer sets the time and the settings of a keyboard with F98 OS and fills its picture slots. Written
for `f98_link.c` and the desktop app's `f98control/f98os.py`. Only tried in simulation.

There is no command to reset the keyboard, enter the bootloader, or read or write the flash as such.

## Reports

32 bytes each way on QMK's raw HID interface (usage page `FF60`, usage `61`). Numbers are little-endian.

| Byte | Request | Answer |
| --- | --- | --- |
| 0 | `98` | `98` |
| 1 | command | command + `80` |
| 2 | number of the request | the same |
| 3 | content | status |
| 4-29 | content | content |
| 30-31 | low 16 bits of the CRC-32 (as in zlib) of bytes 0-29 | the same |

A report with another length, first byte or checksum gets no answer. One request at a time: if no answer comes, the
computer sends the same request with the same number, and the keyboard repeats its answer without doing the work
again. The next request has the number after that (modulo 256). A number up to 128 behind is a late copy and is
ignored.

Status: 0 done, 1 busy, 2 impossible value, 3 no free piece is large enough, 4 the flash chip failed, 5 the clip is
damaged or for another screen, 6 no such upload, 7 identify first, 8 unknown command, 9 blocks are missing, 10 the
checksum of the clip is wrong, 11 no slots.

## Who is there

The app sends nothing before it has found USB ID `FEED:F982` with the descriptor above; the stock firmware has
`0C45:800A`. Then:

**1 identify**: `"F98?"`, 4 random bytes. Answer: `"F98 OS"`, the same 4 bytes, u8 major and u8 minor version of this
protocol, u16 width, u16 height, u8 slots, u8 settings, u8 bytes in a block (24), 7 characters firmware version.

An echo, a recording or another firmware's error cannot look like this. Until it has been asked, and again after a
restart, the keyboard answers everything else with status 7. Another major version means: do not go on.

## Time, settings, slots

| Command | Request | Answer from byte 4 |
| --- | --- | --- |
| 2 status | | u8 job (0 none, 1 receiving, 2 checking or erasing), u8 status of the last job, u8 its session, u8 its slot, u16 year, month, day, weekday (0 = Sunday), hour, minute, second, u8 bits (1 time is set, 2 charging), u8 battery (255 unknown), u8 connection, u8 locks |
| 3 time | u16 year (2000-2099), month, day, hour, minute, second; local time | |
| 4 get settings | u8 first | u8 how many there are, u8 first, then up to 12 times u8 value, u8 length of its list |
| 5 set | u8 setting, u8 value | |
| 6 list slots | u8 first (1-8) | u8 slots, u8 first, 6 times u32 size, 0 if empty |
| | 0 | u8 slots, u8 0, u32 size of the whole region |

Settings have the order of `f98_setting_t`; values count from 0. The last one, the Pong level, cannot be set.

## Pictures

A clip is a file in the F98A format (`slots/f98a.h`), cut into blocks of 24 bytes. The last block is filled with zeros.
A session is a number from 1 to 255 that the computer chooses for each upload or erasure, other than the last one.

**7 begin**: u8 session, u8 slot, u32 size, u32 CRC-32 of the clip. Answer: u8 session, u24 next, u24 limit.
If the same clip was already on its way to the same slot, the upload goes on: use the session and the block that the
answer names. Status 1 names the session of another upload, which can be aborted, or 0 if one is just ending.

**8 write**: byte 2 is the session, bytes 3-5 the number of the block, bytes 6-29 the block. There is no answer to each
one. The keyboard sends, when there is room again and when something is wrong:

    98 88 session status next(u24) limit(u24) missing(u8)

*next* is the first block it does not have; all before it have arrived. Blocks before *limit* may be sent without
waiting: this is the flow control. While the chip erases, the limit stands still. Blocks are taken only in order.
*missing* is 1 if a later block came first: go back to *next*. It is said once for each gap, so if nothing is heard for
60 ms, send block *next* again; a block that is there already is always answered.

**9 finish**: u8 session. Status 9 and u24 next if blocks are missing. Otherwise the clip is read back and checked,
and the directory is replaced. Ask with *status* until the job is 0; then its status is the result.

**10 abort**: u8 session. **11 erase**: u8 session, u8 slot; then *status* as above.

An upload without reports for 30 seconds is given up. Until the new directory is written, in one step, the slot keeps
its old clip, whatever happens. This needs room for both; if there is none, begin says 3.

## What the keyboard can rely on

- Every length, slot, setting, value and date is checked. The clip is decoded by code that treats it as hostile.
- A pass of the main loop starts at most one erase or one program of 256 bytes and never waits for it. Answers that
  cannot be sent are kept, at most one of each kind.
- The clip on the screen pauses during an upload or erasure and then starts again.
- Any program on the computer that may open the device can change settings and pictures, and can wear out the flash
  by sending pictures all day. Nothing in the protocol prevents that.

## Speed

Simulated with one report in each direction per millisecond, a pass of the main loop every millisecond, 45 ms to erase
a sector and 0.7 ms to program a page: 500 KB in 27 s, of which 21 s are the reports and 6 s the erasing. With the
chip's worst times (400 ms, 3 ms) it is about 75 s.
