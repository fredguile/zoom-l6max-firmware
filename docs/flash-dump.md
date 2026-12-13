# The L6max flash dump

`Reference/FLASH.BIN` is a copy of the mixer's whole serial flash, taken on
13 December 2026 with the flash backup image running. Git ignores `Reference/`.

- 2,097,152 bytes, which is the whole 2 MB flash.
- SHA-256 `94bb0a0685b83b37022233b4cf5bff215972e28b0e48f5bae808cad9b255c2e4`.
- The image that was running was `release/backup/L6max.BIN`, SHA-256
  `c225b5a45c8ca4b2282dcec0675b5bae28ae2bcc88d88a73185538b1910ba465`.

## What is in the flash

| Area | From | To | What |
|---|---|---|---|
| Bootloader | 0x00000 | 0x4ffff | The bootloader, with its version at 0x4fffc |
| System image | 0x50000 | 0x1f7fff | MAIN, then the panel image |
| Settings | 0x1f8000 | 0x1fffff | The mixer's settings |

The system area is byte for byte the image that was flashed. Flash address
0x50000 holds the package's offset 0x200, which is MAIN's first byte, and the
two run together to the end of the file. The package's 512-byte header is not
stored in front of it.

MAIN takes 0x107fe8 bytes, so it ends at 0x157fe8. The flash is 0xff from there
to 0x1f2ff8, where eight bytes hold MAIN's length and the version "0110". The
panel image follows at 0x1f3000 and runs to 0x1f8000.

The settings area starts with "Dual AD Calibration". 2,112 of its 32,768 bytes
are neither 0x00 nor 0xff.

The bootloader area starts with the four bytes "FCFB", which is the magic of
NXP's FlexSPI configuration block. The last bytes before the system area are
the copyright string "2025 ZOOM CORPORATION. All Rights Reserved." at 0x4ffc4
and the version "0100" at 0x4fffc.

## The version fields

The firmware reads three versions from the flash.

| Version | Flash address | In the dump |
|---|---|---|
| Boot | 0x4fffc | 0100 |
| System | 0x1f7ffc | 0110 |
| Panel | 0x1f6ffc | 0100 |

The function at 0x8005dfe0 reads 0x4fffc into the string at 0x8020aa80,
0x1f7ffc into the string at 0x8020aa86 and 0x1f6ffc into the string at
0x8020aa8c. The system version is the one the Firmware page shows, which is
why the mixer showed 1.10.

## What the dump settles

The update writes the system image at 0x50000 and leaves the first 0x50000
bytes to the bootloader. The package says the same thing in its flags, where
0x02 means "update the system, not the bootloader".

The dump cannot show whether the update code is able to write the bootloader
area. That is a question for the bootloader's code, which has not been read
yet. `TODO.md` has that as the next action.

## Taking another dump

The README's "Flash backup image" section says how to build the image, put it
on the card and take the dump.
