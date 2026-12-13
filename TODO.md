# What is left to do

The order follows the plan in `docs/porting.md`. `docs/research/` has the L6
project's notes on the same stock code. Their addresses are L6 addresses.

## Recovery

The flash dump is in hand and `docs/flash-dump.md` says what it holds. The
bootloader's code has not been read. Reading it answers four questions about
getting back to a working mixer when the firmware does not start.

- Does the bootloader read PLAY/STOP before it jumps to the system image, or
  does the system image read the key during its own start-up?
- Can the update write the first 0x50000 bytes of flash, where the bootloader
  lives, or does it write only from 0x50000 on?
- Does the update path stay inside the bootloader, or does it call into the
  system image for the card or the flash?
- What does the mixer do when the file on the card is refused, for example
  when its checksum does not match?

Write the answers in `docs/flash-dump.md`.
`docs/research/bootloader_findings.txt` is the guide to the L6's bootloader,
which is a cut-down build of the same codebase.

A mixer that does not start has not been put right on the L6max. The user
decided on 13 December 2026 not to install a deliberately broken image, so
that step stays out of the plan.

## Addresses

The address map places three of the twelve patch sites for the stereo AUX
send. The others are found by reading the L6max code.

- `sa_balance`, `sa_reset1`, `sa_reset2` and `startup_init` in MAIN.
- The five calls in the Main task's receive path.
- The fifteen stock functions the feature calls, apart from `LOCK`.
- The six stock variables. Four of them are candidates, and each has to be
  checked where it is used.
- The limiter loop at 0x2022bfce in the audio code. The L6max has one
  detector loop where the L6 has two.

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
- Keep `README.md` and `docs/porting.md` current as each item lands.
