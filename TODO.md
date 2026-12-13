# What is left to do

The order follows the plan in `docs/porting.md`. `docs/research/` has the L6
project's notes on the same stock code. Their addresses are L6 addresses.

## Recovery

The flash dump is in hand, and the bootloader in it has been read.
`docs/flash-dump.md` says what the dump holds and `docs/bootloader.md` says
what the bootloader does. The code shows that the bootloader reads the keys
itself, that it starts MAIN only from its own decision, and that it re-flashes
the system region from a valid file on the card before it starts MAIN.

Three things are left.

- Confirm on the mixer that a valid file on the card updates without holding
  PLAY/STOP. Put a different valid image on the card, for example the label
  image while the mixer runs stock, and power on without touching a key. If
  the mixer comes up on the card's image, the file drives the update and the
  key is not needed.
- Find what PLAY/STOP does in the L6max bootloader. The bootloader reads the
  key and sends itself a message, and in the boot state that message changes
  nothing. The user updated by holding the key with a file on the card, which
  the file-driven path explains on its own.
- Read what the update state shows after a failed write or verify. The
  bootloader stays in its own loop there and waits for PLAY/STOP to be
  released.

If the file drives the update, a file left on the card is flashed again at
every power-on. After an update, take the file off the card unless that is
what you want.

A deliberately broken image stays out of the plan. The user decided that on
13 December 2026, and the bootloader's code answers the recovery questions
without it.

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
- Keep `README.md`, `docs/` and this file current as each item lands.
