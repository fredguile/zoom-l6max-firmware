# Porting the stereo AUX send to the L6max

This fork carries three things from the L6 project: the stereo AUX send with
its mono/stereo switch, the linked AUX limiters, and the browser patcher. The
take chain, the history files and the REAPER importer are out of scope.

## Where the L6 material is

The L6 sources, tools, checks and experiments are not in this tree. They are
in the `upstream` remote, which is `thade/zoom-l6-firmware`. A local `l6`
branch in this clone points at its `main`.

To bring a file in, run `git checkout upstream/main -- <path>`, or
`git checkout l6 -- <path>` in this clone.

## What to port

| L6 file | Becomes | What it does |
|---|---|---|
| `src/capture/master/stereo_aux.c`, `.h` | `src/l6max/stereo_aux.c`, `.h` | The stereo filter on the stock gain requests |
| `src/capture/master/panel.c` | `src/l6max/panel.c` | The AUX 1 + AUX 2 hold and its LED confirmation |
| `src/capture/master/master_hooks.S` | `src/l6max/hooks.S` | The adapters at each patched site and the two limiter routines |
| `src/capture/master/stock.h` | `src/l6max/stock.h` | The stock addresses, one column for the L6max |
| `src/capture/hook_macros.inc` | `src/l6max/hook_macros.inc` | The save, call, restore convention of an adapter |
| `src/capture/master/master_query.c` | `src/l6max/query.c` | The status query, which reads the flash for the backup |
| `tools/firmware/build_release.py` and the modules it uses | `tools/firmware/build_l6max.py` | The build, the allowed-span checks and the patcher recipe |
| `tests/emulation/verify_stereo_aux*.py`, `verify_aux_limiter.py`, `verify_long_uptime.py`, `verify_patcher.py`, `verify_bootloader.py` | `tests/emulation/` | The emulator checks |
| `tools/device/l6_aux_*.py`, `l6_panel_monitor.py`, `l6_flash_backup.py`, `install_release.py`, `l6_transfer_mode.py` | `tools/device/` | The host helpers, with the L6max port names |

`patcher/` is still the L6 page with the L6 recipes. It stays as the base for
the L6max page until the first L6max recipe exists. `docs/research/` holds the
L6's 165 research notes. They describe the stock code, which is the same
codebase on both mixers, so they are the guide for reading the L6max image.
Their addresses are L6 addresses.

## Order of work

1. **Round trip.** Done. `tools/firmware/build_roundtrip.py` makes an image
   that differs from stock in two bytes. The mixer ran it and sent the changed
   USB name, and the stock file restored with PLAY/STOP held at power-on.
2. **Flash backup and recovery.** The backup image wrote the mixer's flash to
   the card on 13 December 2026. `docs/flash-dump.md` says what the dump
   holds, and `docs/bootloader.md` says what the bootloader does with it. The
   bootloader reads the keys itself, and it re-flashes the system region from
   a valid file on the card before it starts MAIN. Holding PLAY/STOP at
   power-on has been tried on the L6max, and the mixer flashed the file that
   was on the card. A deliberately broken image is not part of the plan. The
   code shows that a broken system image is put right by a valid file on the
   card, and that is cheaper to confirm with a valid image than with a broken
   one.
3. **Addresses.** `tools/firmware/map_l6_to_l6max.py` gives the first pass.
   The sites it does not place are found by reading the L6max code.
4. **Build.** One script assembles the image: the patched sites in MAIN, the
   two call sites in the audio code, the added code in the freed source span,
   two more loader records, and the checksum. Everything else stays stock.
5. **Features.** The switch is AUX 1 and AUX 2 pressed together. In stereo,
   both AUX lights stay lit and do not blink.
6. **Checks.** The emulator runs the L6max image with the added code. The
   browser patcher gets a recipe for `L6max.BIN`.

## First-pass address map

The map lines up 125,644 of the L6's 268,694 instructions (46.8%) and 8,850 of
its 55,012 audio bytes (16.1%). For the 40 addresses the stereo AUX feature
uses, this is what it places.

| Kind | Placed | Not placed |
|---|---|---|
| Patch sites in MAIN (12) | `sa_ramp` 0x80014000, `sa_mono_pan` 0x80004380, `startup_idle` 0x8008ecb8 | `sa_balance`, `sa_reset1`, `sa_reset2`, `startup_init`, the five receive calls |
| Stock functions (16) | `LOCK` 0x80091048 | the other 15 |
| Stock variables (10) | candidates: `CONFIG` 0x8045ff84, `CURRENT_TCB` 0x808a3af0, `AUX_GAINS` 0x2000e400, `PAN_FACTORS` 0x20016ad0 | the other 6 |
| Audio sites (2) | none by bytes | the limiter detector loop occurs once in the L6max audio code, at 0x2022bfce |

The three placed patch sites have the same instruction bytes as on the L6,
except `sa_mono_pan`, whose second instruction carries a different constant.
The variable candidates come from the constants that lined-up code loads, so
each one has to be checked where it is used. The L6 has one detector loop per
AUX jack. The L6max audio code has one loop with the same first and third
instructions, so its limiters have to be read before the linked limiters can
be ported.

## Bring-up functions

The flash backup needs the stock flash read and the stock file calls. The
address map places the file calls (`tools/firmware/l6_bringup_sites.json`):

| L6 v1.20 | L6max | Function |
|---|---|---|
| 0x800616a9 | 0x800771a0 | open a file |
| 0x8005d8b9 | 0x800733e0 | close a handle |
| 0x80061ce1 | 0x800777c8 | read from a handle |
| 0x80063971 | 0x800795c8 | write to a handle |
| 0x80063639 | 0x800792a0 | delete a file |

The L6max's own update code shows how they are called. Paths are UTF-16 and
start with `A:\`, for example `A:\L6max.BIN` at 0x800c416c. Reading uses mode
0 and size 0x100. Writing a new file uses mode 0x102 and size 0x180, as the
code that writes `A:\ZOOM_L6max.sys` does.

The flash read is at 0x80021a30, which the version display calls for the
three installed versions. It takes an offset, a destination and a length, and
refuses a read that would pass 0x200000. The flash is 2 MB. The bootloader
occupies 0x0 to 0x50000, the system 0x50000 to 0x1f8000, and the last 32 KB
holds settings.

The stock compressor packs the audio code from 0x10428 bytes to 0xa673, and
the packed bytes expand back to the same code. That leaves 0x5db5 bytes in
the audio source span for packed added code, which is the room the release
layout needs.

## Flash backup image

`tools/firmware/build_backup.py` makes the image, and
`tests/emulation/verify_backup.py` checks it in an emulator. The added code
is `src/l6max/label_hook.S` and `src/l6max/backup.c`. When the Firmware page
is drawn, the hook makes the page's own formatting call, appends the letter c,
and then runs the backup once. The backup writes the whole flash, 0x200000
bytes, to `A:\FLASH.BIN` in 512 pieces of 4096 bytes. Each piece is sixteen
flash reads of 256 bytes.

The added code is 360 bytes, which is more than the 104 empty bytes after the
loader's table. It goes in the span the audio code's loader record reads from,
which is free once that record has run.

| What | Address | Bytes |
|---|---|---|
| Packed audio code | 0x800f4a48 | 0xa673 |
| Added code | 0x800ff0bc | 0x168 |
| Globals | 0x800ff8c0 | 0x1020 |
| Packed added code | 0x801008e0 | 0x157 |

The audio code's record now uses the stock decoder, so the audio code is the
stock one after start-up. Two more records in the empty slots after the table
expand the added code to its place and zero its globals. The table's end
pointer moves from 0x800e8c98 to 0x800e8cb8.

The file calls follow the L6max's own code. Opening for reading uses mode 0
and size 0x100, and creating uses mode 0x102 and size 0x180. Both return zero
on success. The buffer's cache lines are cleaned and invalidated by writing
their addresses to 0xE000EF70 before each flash read and before each write, as
the L6's query does.

The Main task has a 32,768-byte stack. Its creation call at 0x8007eeea passes
0x2000 words for the task named "Main". A count of the direct calls below the
file open puts its deepest path at about 2.1 KB, and that count does not
follow indirect calls. The L6's worker task, which writes files, used 3,188
bytes of its 8,192-byte stack in total, measured on the mixer.

The emulator check links the added code again, so it compares the image with
the code and not with the build's record of it. The stock file calls and the
flash read are replaced by stubs. The image ran on the mixer on 13 December
2026 and wrote the dump that `docs/flash-dump.md` describes.

## Versioning

The package's version field stays at the stock value, so Zoom's Editor and the
bootloader see stock. The Firmware page shows the stock version with the letter
c appended, for example "1.10c".

The hook is one instruction site, and it exists only on the L6max. The
Firmware page's draw function, 0x80039448, copies the installed system
version into an eight-byte text buffer at 0x80039486. The patch replaces that
four-byte call with a branch to a routine in the added code. The routine makes
the same call, so the buffer holds the stock version. It then writes "c" and a
terminator after it and resumes at 0x8003948a.

Only that line of the page changes. The version string the rest of the
firmware uses, at 0x8020aa86, stays stock, and so do the update screen and the
"Version: %s" message. The letter is a constant in the routine, and the label
follows whichever stock version the build was made from. The page has room
for the fifth character. The mixer showed 1.10c with the first image that
carried the hook.
