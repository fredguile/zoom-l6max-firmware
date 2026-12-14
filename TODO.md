# What is left to do

The order follows the plan in `docs/porting.md`. `docs/research/` has the L6
project's notes on the same stock code. Their addresses are L6 addresses.

## Recovery

The flash dump is in hand, and the bootloader in it has been read.
`docs/flash-dump.md` says what the dump holds and `docs/bootloader.md` says
what the bootloader does. The code shows that the bootloader reads the keys
itself and that it starts MAIN only from its own decision.

On 14 December 2026 the user settled how an update starts. With a valid
`L6max.BIN` on the card and no key held, the mixer started on the firmware it
already had. With PLAY/STOP held, it flashed the file. Recovery is therefore a
valid file on the card and PLAY/STOP held at power-on, and a file left on the
card does not re-flash the mixer by itself.

Two things are left.

- Find the code that gates the update on PLAY/STOP. The bootloader's decision
  function has no key check in the part that was read, and the first stage
  reads pins as well.
- Read what the update state shows after a failed write or verify. The
  bootloader stays in its own loop there and waits for PLAY/STOP to be
  released.

A deliberately broken image stays out of the plan. The user decided that on
13 December 2026, and the mixer has restored a working system twice without
it.

## Addresses

`tools/firmware/l6max_stereo_aux_sites.json` holds the L6max address for each
of the 40 sites, with how it was found. `docs/porting.md` has the map and the
differences from the L6.

Four things are left.

- The two reset sites. The L6max has no reset veneer of the L6's shape. Its
  two reset paths end with a bulk recompute that stores the gains directly, so
  the port needs a hook that re-issues the gains through the filter.
- The panel key indices of AUX 1, AUX 2, EFX and PAN on the L6max.
- Which of the L6max's ten view LEDs are AUX 1 and AUX 2.
- Two spare bytes in the L6max's global settings block for the mode.

## Build

- One script assembles the release image. It patches the sites in MAIN and
  the two call sites in the audio code, places the added code in the freed
  audio source span, adds the loader records, recomputes the checksum, and
  refuses any byte that changes outside the planned spans.
  `tools/firmware/build_backup.py` is the model for the placement and the
  checks.
- The browser patcher gets a recipe for `L6max.BIN`.

## Features

- The stereo AUX send, switched by AUX 1 and AUX 2 pressed together.
- In stereo, both AUX lights stay lit and do not blink.
- The linked AUX limiters.

## Checks

- Emulator checks for the stereo AUX send, the limiters and a long run.
- The browser patcher page, which is still the L6 page.
- The host helpers in `tools/device/`, for a computer that can see the mixer
  over USB.

## Housekeeping

- Keep Zoom's firmware out of git. It lives in `Reference/`, which git
  ignores.
- Keep `README.md`, `docs/` and this file current as each item lands.
