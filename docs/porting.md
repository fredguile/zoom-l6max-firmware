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

1. **Round trip.** `tools/firmware/build_roundtrip.py` makes an image that
   differs from stock in two bytes. Install it, look at the USB name, then put
   the stock file back. Nothing else starts until stock restores.
2. **Flash backup and recovery.** Port the status query, dump the mixer's
   flash, and read the bootloader in the dump. Then install a deliberately
   broken image and recover it by holding PLAY/STOP at power-on. Zoom's
   update guide says that path starts the update. It has not been tried on an
   L6max.
3. **Addresses.** `tools/firmware/map_l6_to_l6max.py` gives the first pass.
   The sites it does not place are found by reading the L6max code.
4. **Build.** One script assembles the image: the patched sites in MAIN, the
   two call sites in the audio code, the added code in the freed source span,
   two more loader records, and the checksum. Everything else stays stock.
5. **Features.** The switch is AUX 1 and AUX 2 pressed together. Whether the
   AUX lights blink for as long as stereo is on is still open.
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

## Versioning

The version field is four characters, at 0x1a31fc and 0x1a81fc. The Firmware
page shows the MAIN version as the characters at positions 1, 2 and 3 with a
dot between the first two, so "0110" shows as "1.10" and "011a" as "1.1a". A
five-character version such as "1.10a" needs a hook at the formatting call,
0x8000aade.

The Editor checks the firmware version. On the L6, Editor 2.0.0 refused to
connect to Zoom's v1.20, so a version it does not know may lock it out. The
choice waits on what the L6max Editor does with the 1.11 test image.

- **Letter in the field.** "011a" shows as "1.1a".
- **New range.** "0200" shows as "2.00", and the README maps each custom
  version to the stock version it was built from.
- **Stock field, own display.** The package stays at "0110", and a hook writes
  "1.10a" into the Firmware page's row.
