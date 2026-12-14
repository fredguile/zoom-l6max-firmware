# Custom firmware for the Zoom LiveTrak L6max

## Disclaimer

This firmware is not supported by Zoom. Zoom neither provides nor endorses
it.

The images here change the firmware that runs on the mixer, and a mistake in
one of them can leave a unit that does not start. Neither the author of this
repository nor any company or person behind it can be held responsible for
damage to a mixer caused by installing one of these images.

Installing one of these images is at your own risk.

An L6max-only fork of [thade/zoom-l6-firmware](https://github.com/thade/zoom-l6-firmware),
which makes custom firmware for the Zoom LiveTrak L6. This fork carries two
of its features: a stereo AUX send with a mono/stereo switch, and linked AUX
limiters. The browser patcher is still the L6's and has no recipe for the
L6max image.

Four test images exist, and all four have been installed on a mixer. The
first changed one letter of the USB product name, the second made the
Firmware page show the version as "1.10c", the third writes the mixer's
flash to the card, and the fourth asks whether two bytes of the saved
settings survive a power cycle. The stock firmware went back with PLAY/STOP
held at power-on.

The release image is on the mixer and it works. The next section says what
it does and what is still rough.

## Current state

The release image is on the mixer and it works. Holding AUX 1 for 1.5
seconds turns the stereo AUX pair on, and holding it again turns it off.
AUX 1 carries left and AUX 2 right, each channel's AUX 1 send sets how loud
it is in the pair, its pan places it, and the two AUX limiters share one gain
so the image does not move when one side limits. Both AUX lights stay lit
while the pair is on. The user confirmed the switch on 14 December 2026.

The mixer starts mono at every power-on. The mode is a word in the added
code's globals, and the loader zeroes them at start-up.

Two things are rough.

- The stereo send starts at the mono AUX 1 send, so with the AUX 1 send at
  0.25 the stereo send reads 0.25 as well. Setting the send values to zero
  on a mode change does not fix that on its own. The knob keeps its own
  position for the send of a track, so a send that was set to zero behind
  the knob's back jumps back on the first turn. Resetting that knob state
  would mean touching the state of every track, and the side effects of that
  have not been measured.
- There is no message on the screen when the mode changes. The screen shows
  the send as it always does.

The browser patcher is still the L6 page and has no recipe for the L6max
image. The committed emulator checks cover the loader, the patch sites, the
Firmware page and the hold. The checks for the stereo filter, the lights
and the limiters are not written yet.

## What is here

- `docs/image-layout.md` says what is in the L6max package and where.
- `docs/flash-dump.md` says what a mixer's flash holds.
- `docs/bootloader.md` says what the bootloader does at power-on and how it
  updates from the card.
- `docs/porting.md` says what is carried over from the L6, in which order, and
  where each address of the stereo AUX send sits on the L6max.
- `TODO.md` lists what is left to do.
- `docs/research/` holds the L6 project's research notes. They describe the
  stock code, which is the same codebase on both mixers.
- `tools/firmware/inspect_l6max.py` prints the package layout.
- `tools/firmware/inspect_boot.py` prints the bootloader's layout from a flash
  dump.
- `tools/firmware/map_l6_to_l6max.py` lines the L6 and L6max images up and
  writes `tools/firmware/l6_to_l6max_map.json`.
- `tools/firmware/l6max_stereo_aux_sites.json` holds the L6max address for
  each site the stereo AUX send, its switch and the linked limiters use.
- `tools/firmware/build_roundtrip.py` makes the first test image.
- `tools/firmware/build_label.py` makes the first image with added code, from
  `src/l6max/label.S`.
- `tests/emulation/verify_label.py` checks that image in an emulator.
- `tools/firmware/build_backup.py` makes the image that writes the mixer's
  flash to the card, from `src/l6max/label_hook.S` and `src/l6max/backup.c`.
- `tests/emulation/verify_backup.py` checks that image in an emulator.
- `tools/firmware/build_probe.py` makes the image that shows whether two bytes
  of the saved settings survive a power cycle, from `src/l6max/probe.S`.
- `tests/emulation/verify_probe.py` checks that image in an emulator.
- `tools/firmware/build_l6max.py` makes the release image, from
  `src/l6max/hooks.S`, `src/l6max/stereo_aux.c` and `src/l6max/panel.c`.
- `tests/emulation/verify_l6max.py` checks that image's loader, patch sites
  and Firmware page in an emulator.
- `tests/emulation/verify_hold.py` checks the AUX 1 hold against the stock key
  code, and the lights of the diagnostic image.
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
letter m of the USB product name in upper case, and its checksum. Two bytes
differ from stock, at offsets 0xccc6d and 0x1ff. The version stays at Zoom's
1.10.

To try it, copy the file to the top folder of a card that was formatted in the
L6max, then follow Zoom's update guide. In short, power on with the card in,
choose "Execute" on the confirmation screen, power off, and power on again.
The USB product name the computer reads from the mixer then becomes
"ZOOM L6Max".

A name that Windows shows in Device Manager can come from its driver or from
a cached description, so it may stay "ZOOM L6max" even when the mixer sends
the new one. USBView shows what the mixer sends. Attaching the mixer to WSL2
with usbipd and running `lsusb -v` shows it too.

To put the stock firmware back, copy Zoom's `L6max.bin` to the card as
`L6max.BIN` and update again. Powering on while pressing PLAY/STOP starts the
update. That has been tried on the L6max, and the mixer flashed the file that
was on the card. Without the key held the mixer does not update, so a file
left on the card does not re-flash it at every power-on.

## Version label image

```sh
python tools/firmware/build_label.py
```

This writes `release/label/L6max.BIN`. It is the stock package with one added
routine, one more loader record, the table's end pointer moved by one record,
the call at 0x80039486 turned into a branch to the routine, and the checksum.
55 bytes differ from stock. The version in the package stays at Zoom's 1.10.

On the mixer, **System**, then **Firmware** shows the system version as
"1.10c". The Editor and the bootloader still see 1.10.

`tests/emulation/verify_label.py` runs the loader's records and the page call
in an emulator. It checks that the routine is placed at 0x800f5000, that the
audio code is unchanged, and that the page's text buffer holds "1.10c".

## Flash backup image

```sh
python tools/firmware/build_backup.py
```

This writes `release/backup/L6max.BIN`. It is the label image with more added
code. When **System**, then **Firmware** is opened, the mixer shows "1.10c"
and writes its whole 2 MB flash to `A:\FLASH.BIN` on the card, once. The
mixer does not answer the panel until the file is written, which takes several
seconds. If the file is already on the card it is left alone.

The added code is larger than the empty slots after the loader's table, so it
lives in the span the audio code's loader record reads from. The audio code is
stored packed, 0x10428 bytes in 0xa673, and its record now uses the stock
decoder. Two more loader records expand the added code to 0x800ff0bc and zero
its globals at 0x800ff8c0. 42,343 bytes differ from stock.

`tests/emulation/verify_backup.py` runs the loader's records and the page call
in an emulator, with the stock file calls and the flash read replaced by
stubs. It checks that the audio code is the stock one, and that the call reads
the flash in 256-byte pieces and writes 512 pieces of 4096 bytes that are the
flash. A second call does nothing. It also runs the cases where the file is
already on the card, where it cannot be made, and where a read or a write
fails.

This image ran on the mixer on 13 December 2026. It wrote the dump that
`docs/flash-dump.md` describes.

## Mode-bytes probe image

```sh
python tools/firmware/build_probe.py
```

This writes `release/probe/L6max.BIN`. It is the stock package with one added
routine, one more loader record, the table's end pointer moved by one record,
the call at 0x80039486 turned into a branch to the routine, and the checksum.
89 bytes differ from stock.

The routine reads the two bytes at CONFIG+0xb1c and CONFIG+0xb1d, which are in
the last part of the saved settings block and have no settings accessor. If
they do not hold a5 5a, it writes a5 5a, asks for a settings save, and the
Firmware page shows the version with the letter c. If they do hold a5 5a, the
page shows the letter d, because the two bytes came back from the flash.

To run the check, copy the file to the card as `L6max.BIN`, update with
PLAY/STOP held at power-on, and open **System**, then **Firmware**. The page
shows 1.10c. Power the mixer off and on again, and open the page once. A
1.10d means the two bytes are saved and loaded with the rest of the settings.

Only the first look after a power cycle answers the question. The probe writes
the two bytes on every look where they are missing, so a second look in the
same boot shows 1.10d whatever the flash holds.

The check ran on 14 December 2026. On every run the first look after a power
cycle showed 1.10c and the second look in the same boot showed 1.10d, so the
settings did not carry the two bytes back. The stereo AUX mode is not
persisted. The mixer starts mono at every power-on, and the AUX 1 hold turns
stereo on until the power goes off.

`tests/emulation/verify_probe.py` runs the loader's records and the page call
in an emulator, with the save request replaced by a stub that counts the
calls. It checks that the first call writes the two bytes, asks for one save
and leaves "1.10c", and that the second call finds them and leaves "1.10d".

## Release image

```sh
python tools/firmware/build_l6max.py
```

This writes `release/l6max/L6max.BIN`. It is the stock package with the
stereo AUX send, its switch and the linked AUX limiters.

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

Four release images ran on the mixer on 14 December 2026 and none of them
turned the pair on from a hold. The first two read the hold from the key state
word, which reads 1 for both AUX buttons whatever they do. The third timed it
from the moment AUX 1 was let go instead of the moment it went down. The
fourth timed it from the press, the way the stock code reads the same event,
but it looked for the id 13, and the mixer sends the id 25 for the AUX 1
button. The fifth uses the id 25 and has not been on the mixer.
`tests/emulation/verify_l6max.py` checks the loader, the patch sites and the
Firmware page, which shows "1.10c". `tests/emulation/verify_hold.py` checks
the hold against the stock key code. The emulator checks for the filter, the
lights and the limiters are not written yet.

## Diagnostic image

```sh
python tools/firmware/build_l6max.py --diagnostic
```

This writes `release/l6max/L6max-diag.BIN`. It is the release image with six
lights that show what the mixer told the added code. Copy it to the card as
`L6max.BIN` and update with PLAY/STOP held at power-on.

The six lights with a name on the panel carry the id of the last key event in
binary. The light of the view 0 counts 1, AUX 1 counts 2, AUX 2 counts 4, EFX
counts 8, SUBMIX counts 16 and PAN counts 32. Add up the lights that are on.
Only those six lights are on, so the mixer's own view light is off.

After the update, press nothing and look: no light should be on, because no
key event has arrived yet. Then press AUX 1 once and look again.

On 14 December 2026 the light of the view 0, EFX and SUBMIX came on, which is
the id 25. That is the id the mixer sends for the AUX 1 button. The light of
the view 0 is the HIGH button's light, so the view numbers are the L6max's
own.

## Versioning

The package keeps Zoom's version, so Zoom's Editor and the bootloader see
stock. The mixer's Firmware page shows the stock version with the letter c
appended, for example "1.10c".

## Licence

MIT for this repository's code and documentation, see `LICENSE`. Zoom's
firmware is not included. Zoom's licence forbids altering or reverse-engineering
its firmware without permission. See the disclaimer at the top of this file.
