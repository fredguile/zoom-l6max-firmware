# Custom firmware for the Zoom LiveTrak L6max

## Disclaimer

This firmware is not supported by Zoom. Zoom neither provides nor endorses
it.

The images here change the firmware that runs on the mixer, and a mistake in
one of them can leave a unit that does not start. Neither the author of this
repository nor any company or person behind it can be held responsible for
damage to a mixer caused by installing one of these images.

Installing one of these images is at your own risk.

## What this is

An L6max-only fork of [thade/zoom-l6-firmware](https://github.com/thade/zoom-l6-firmware),
which makes custom firmware for the Zoom LiveTrak L6. This fork carries two
of its features:

- **A stereo AUX send with a mono/stereo switch.** Hold AUX 1 for 1.5 seconds
  and the pair turns on. AUX 1 carries left and AUX 2 right, each channel's
  AUX 1 send sets how loud it is in the pair and its pan places it. Hold AUX 1
  again and the pair turns off. The mixer starts mono at every power-on.
- **Linked AUX limiters.** In stereo the two AUX limiters share one gain, so
  the image does not move when one side limits.

## Current state

The release image is on the mixer and it works. The user confirmed the switch
on 14 December 2026. Two things are rough.

- The stereo send starts at the mono AUX 1 send, so with the AUX 1 send at
  0.25 the stereo send reads 0.25 as well. Setting the send values to zero on
  a mode change does not fix that on its own. The knob keeps its own position
  for the send of a track, so a send that was set to zero behind the knob's
  back jumps back on the first turn. Resetting that knob state would mean
  touching the state of every track, and the side effects of that have not
  been measured.
- There is no message on the screen when the mode changes. The screen shows
  the send as it always does.

`TODO.md` lists what is left to do.

## Setup

No firmware is in this repository, and that is on purpose.

- **The built images are not in git.** They are build outputs. The build
  writes `release/l6max/L6max.BIN`, and that file is what goes on the card.
- **Zoom's own firmware is not in git.** It is Zoom's, and it is on Zoom's
  website. A build starts from it.

Download `L6max_v1.10_E.zip` from Zoom's website, and `L6_v1.20_E.zip` if you
want the address map. Put them in `Reference/`, which git ignores.

- `Reference/L6max_v1.10_E/L6max.bin` from Zoom's `L6max_v1.10_E.zip`.
- `Reference/L6_v1.20_E/L6.BIN` from Zoom's `L6_v1.20_E.zip`, which only the
  address map needs.

Python 3.12 or newer, then:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

## The release image

```sh
python tools/firmware/build_l6max.py
```

This writes `release/l6max/L6max.BIN`. It is the stock package with the
stereo AUX send, its switch and the linked limiters.

- **Mono at every power-on.** AUX 1 and AUX 2 are the stock two sends.
- **Stereo.** Hold AUX 1 for 1.5 seconds. AUX 1 carries left and AUX 2
  right. Each channel's AUX 1 send sets how loud it is in the pair, and its
  pan places it.
- **Leaving stereo.** Hold AUX 1 for 1.5 seconds again. The mixer goes back
  to the two mono sends.
- **The stereo send.** In stereo there is one send value, and it is a third
  value. The mono AUX 1 and AUX 2 sends are kept and come back when you
  leave. The first time you turn stereo on after a power cycle, the stereo
  send starts at the mono AUX 1 send. After that it keeps its own value until
  the power goes off.
- **Lights.** In stereo both AUX lights stay lit in every view. The AUX 2
  view shows the stereo send.
- **Limiters.** In stereo the two AUX limiters share one gain, so the image
  does not move when one side limits.

`tests/emulation/verify_l6max.py` checks the loader, the patch sites and the
Firmware page, which shows "1.10c". `tests/emulation/verify_hold.py` checks
the hold against the stock key code.

## Putting an image on the mixer

Copy the file to the top folder of a card that was formatted in the L6max as
`L6max.BIN`, then follow Zoom's update guide: power on with the card in,
choose "Execute" on the confirmation screen, power off, and power on again.

Powering on with PLAY/STOP held starts the update as well. That is how the
stock firmware went back after each trial: copy Zoom's `L6max.bin` to the
card as `L6max.BIN` and update again. Without the key held the mixer does
not update, so a file left on the card does not re-flash it at every
power-on.

A name that Windows shows in Device Manager can come from its driver or from
a cached description, so it may stay "ZOOM L6max" even when the mixer sends
the new one. USBView shows what the mixer sends.

## What is here

- `docs/porting.md` says what is carried over from the L6, in which order, and
  where each address of the stereo AUX send sits on the L6max.
- `docs/image-layout.md` says what is in the L6max package and where.
- `docs/flash-dump.md` says what a mixer's flash holds.
- `docs/bootloader.md` says what the bootloader does at power-on and how it
  updates from the card.
- `TODO.md` lists what is left to do.
- `docs/research/` holds the L6 project's research notes. They describe the
  stock code, which is the same codebase on both mixers.
- `tools/firmware/` builds the image and holds the address map.
- `tests/emulation/` checks the image in an emulator.

## Versioning

The package keeps Zoom's version, so Zoom's Editor and the bootloader see
stock. The mixer's Firmware page shows the stock version with the letter c
appended, for example "1.10c".

## Licence

MIT for this repository's code and documentation, see `LICENSE`. Zoom's
firmware is not included. Zoom's licence forbids altering or reverse-engineering
its firmware without permission. See the disclaimer at the top of this file.
