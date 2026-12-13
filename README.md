# Custom firmware for the Zoom LiveTrak L6max

An L6max-only fork of [thade/zoom-l6-firmware](https://github.com/thade/zoom-l6-firmware),
which makes custom firmware for the Zoom LiveTrak L6. This fork carries three
of its features: a stereo AUX send with a mono/stereo switch, linked AUX
limiters, and a browser patcher.

Nothing has been installed on a mixer yet. What exists so far is the image
layout of Zoom's L6max v1.10 package, a first address map from the L6, and a
first test image.

## What is here

- `docs/image-layout.md` says what is in the L6max package and where.
- `docs/porting.md` says what is carried over from the L6, in which order, and
  what the first address map places.
- `docs/research/` holds the L6 project's research notes. They describe the
  stock code, which is the same codebase on both mixers.
- `tools/firmware/inspect_l6max.py` prints the package layout.
- `tools/firmware/map_l6_to_l6max.py` lines the L6 and L6max images up and
  writes `tools/firmware/l6_to_l6max_map.json`.
- `tools/firmware/build_roundtrip.py` makes the first test image.
- `patcher/` is still the L6 page and its recipes.

## Setup

Python 3.12 or newer, then:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Put Zoom's firmware in `Reference/`, which git ignores.

- `Reference/L6max_v1.10_E/L6max.bin` from Zoom's `L6max_v1.10_E.zip`.
- `Reference/L6_v1.20_E/L6.BIN` from Zoom's `L6_v1.20_E.zip`, which only the
  address map needs.

## First test

```sh
python tools/firmware/build_roundtrip.py
```

This writes `release/roundtrip/L6max.BIN`. It is the stock package with the
last letter of the USB product name in upper case, and with the version string
at 1.11 in both trailers. Four bytes differ from stock, at offsets 0xccc6f,
0x1a31fc, 0x1a81fc and 0x1ff.

To try it, copy the file to the top folder of a card that was formatted in the
L6max, then follow Zoom's update guide. In short, power on with the card in,
choose "Execute" on the confirmation screen, power off, and power on again.
The mixer then reports version 1.11 on its System, Firmware page, and the USB
product name the computer reads from the mixer becomes "ZOOM L6MAX".

A name that Windows shows in Device Manager can come from its driver or from
a cached description, so it may stay "ZOOM L6max" even when the mixer sends
the new one. USBView shows what the mixer sends. Attaching the mixer to WSL2
with usbipd and running `lsusb -v` shows it too.

To put the stock firmware back, copy Zoom's `L6max.bin` to the card as
`L6max.BIN` and update again. If the mixer does not start, power it on while
pressing PLAY/STOP. Zoom's guide says that starts the update.

## Versioning

The package keeps Zoom's version, so Zoom's Editor and the bootloader see
stock. The mixer's Firmware page shows the stock version with the letter c
appended, for example "1.10c".

## Licence

MIT for this repository's code and documentation, see `LICENSE`. Zoom's
firmware is not included. Zoom's licence forbids altering or reverse-engineering
its firmware without permission, so installing a modified image is your
decision and your responsibility.
