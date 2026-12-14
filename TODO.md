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
differences from the L6. 34 of the 40 are placed. The four receive sites the
L6max does not have are covered by its one receive call. The two reset
functions have no L6max counterpart, because the L6max resets through its own
two paths and the hooks go on the recompute calls at their ends.

Nothing is left. The mixer confirmed the panel behaviour on 14 December 2026.
Pressing AUX 1 lit exactly the AUX 1 LED, pressing AUX 2 lit exactly the AUX 2
LED, the pair switched the view to AUX 2, and holding both for more than two
seconds did nothing. The mode is not persisted. The user decided that on
14 December 2026. It is a variable in the added code's globals, which the
loader's record zeroes at start-up, so the mixer starts mono at every power-on
and the switch turns stereo on until the power goes off.

The probe image ran on the mixer the same day. On every run the first look
after a power cycle showed c and the second look in the same boot showed d,
which the probe produces on its own because it writes the bytes on every look
where they are missing. The settings did not carry the two bytes back in any
run. The probe is not needed for the plan.

## Build

Done. `tools/firmware/build_l6max.py` assembles `release/l6max/L6max.BIN`. It
patches the ten sites in MAIN and the two call sites in the audio code,
places the added code in the freed audio source span, adds the two loader
records, recomputes the checksum, and refuses any byte that changes outside
the planned spans. `tests/emulation/verify_l6max.py` runs the loader's
records, the patch sites and the Firmware page hook in an emulator.

- The browser patcher still needs a recipe for `L6max.BIN`.

## Features

Written. Four images ran on the mixer on 14 December 2026 and none of them
turned the pair on from a hold. The first diagnostic image showed that the
key hook runs and that no AUX 1 event carries the id 13. The second one read
the id out of the event: the mixer sends the id 25 for the AUX 1 button. The
fifth image uses that id, and the user confirmed on the mixer that it turns
the pair on and off.

- The stereo AUX send. Holding AUX 1 for 1.5 s turns the pair on, and
  holding it again turns it off.
- The stereo send is a third value, set only while the pair is on. The mono
  AUX 1 and AUX 2 sends are untouched and come back. The stereo send starts
  at the mono AUX 1 send the first time, so it reads as the mono send.
- Not known: where the knob keeps its own position for the send of a track,
  and how that would be reset. Setting the send values to zero alone leaves
  the knob where it was, and the send jumps back on the first turn. Resetting
  the knob state would mean touching every track, and the side effects of
  that have not been measured.
- In stereo, both AUX lights stay lit in every view and do not blink, and the
  AUX 2 view shows the stereo send. The view drawing function at 0x80053c30
  is hooked for that.
- The linked AUX limiters.
- The mode is not saved. The mixer starts mono at every power-on.
- A message on the screen when the mode changes is not built. It needs one
  more experiment on the mixer.

## Checks

- `tests/emulation/verify_l6max.py` checks the loader, the patch sites and
  the Firmware page.
- `tests/emulation/verify_hold.py` checks the hold. It runs the stock key
  handler and the stock view switch on the two AUX 1 events, then the image's
  key hook, poll task and receive hook.
- Still to write: the emulator checks for the stereo filter, the lights, the
  limiters and a long run.
- The browser patcher page, which is still the L6 page.
- The host helpers in `tools/device/`, for a computer that can see the mixer
  over USB.

## Housekeeping

- Keep Zoom's firmware out of git. It lives in `Reference/`, which git
  ignores.
- Keep `README.md`, `docs/` and this file current as each item lands.
