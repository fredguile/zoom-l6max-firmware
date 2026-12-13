# L6max firmware image layout

What is in Zoom's L6max v1.10 package and where. Measured on 13 December 2026
with `tools/firmware/inspect_l6max.py`, which prints all of it from the stock
file. Every offset below is a file offset unless it says otherwise.

The stock file is `L6max.bin` from `L6max_v1.10_E.zip`, 1,737,216 bytes,
SHA-256 `4e20f92c9c5131ed082c0feec2b2d7d0445fb576296f11f6dace56a4fc0c9b47`.
The tools refuse any other file.

## Package

| What | Offset | Value |
|---|---|---|
| Name | 0x00 | "L6max System Data" |
| Flags | 0x60 | 0x02, which updates the system and not the bootloader |
| Hardware mask | 0x64 | 0x40 |
| BOOT descriptor | 0x68 | offset 0, length 0 |
| MAIN descriptor | 0x74 | offset 0x100, length 0x1a8100 |
| Component header | 0x100 | "L6max Main Data" |
| Checksum | 0x1fc | big-endian byte sum of the file from 0x200 on |
| MAIN | 0x200 | MAIN's first byte, which is loaded to 0x80000000 |

The package has the same shape as the L6's. The L6's header says "L6 System
Data", its mask is 0x01, and its MAIN is loaded to 0x80001000.

## Regions

- **MAIN** runs from 0x200 to 0x1a3200. The bootloader copies the first
  0x107fe8 bytes to RAM at 0x80000000. The rest of the span is reserved and
  filled with 0xff. The last eight bytes of the span hold the length 0x107fe8
  and the version "0110".
- **The panel image** runs from 0x1a3200 to the end of the file, 0x5000 bytes.
  It has its own vector table, with initial stack pointer 0x20001df0 and reset
  vector 0x08000181. Its last eight bytes hold the same length and version.

The L6's package has a third region, a 1 MB audio guide, which the L6max does
not have. The L6's bootloader reads the load length from the last trailer in
the package, and the L6max's last trailer holds 0x107fe8 in the same place.

## The loader

MAIN's start-up code runs a table of records. Each record is 16 bytes: source,
destination, length, helper.

- The table is at 0x800e8be8 and has 11 records.
- The loop at 0x800008f8 runs them in order, from the table's start to the
  address stored at 0x80000924.
- Six empty record slots follow the table, up to 0x800e8d00, where the first
  record's source begins.
- The helpers are 0x80000928 (decode), 0x80093e60 (copy) and 0x80093e70
  (zero). The zero helper ignores the source.

| # | Helper | Source | Destination | Length |
|---|---|---|---|---|
| 0 | decode | 0x800e8d00 | 0x80200000 | 0xa100 |
| 1 | decode | 0x800ecf00 | 0x80d00000 | 0xbb800 |
| 2 | copy | 0x800ee688 | 0x00000000 | 0x5b4c |
| 3 | decode | 0x800f4888 | 0x20000000 | 0x7ce0 |
| 4 | copy | 0x800f4a48 | 0x20220000 | 0x10428 |
| 5 | copy | 0x80104e70 | 0x20280000 | 0x2ff8 |
| 6 | decode | 0x80107e68 | 0x20282ff8 | 0x8954 |
| 7 | zero | | 0x8020a100 | 0x717088 |
| 8 | zero | | 0x80dbb800 | 0x2e28800 |
| 9 | zero | | 0x20007ce0 | 0x1112c |
| 10 | zero | | 0x2028b94c | 0x1b7f0 |

The three helpers are the same instructions as the L6's at 0x80001994,
0x8007ab58 and 0x8007ab68. `tools/firmware/scatter_codec.py` decodes the
L6max's compressed records.

## The audio code

Record 4 copies 0x10428 bytes from 0x800f4a48 to 0x20220000. It is a plain
copy, as in the L6's v1.20. Once the copy has run, the source span
0x800f4a48 to 0x80104e70 is free. That is 66,600 bytes for added code, which
two more records at the end of the table would place.

## The USB product name

"ZOOM L6max" is in the loaded image twice.

- At 0xccc66, which is 0x800cca66 once loaded. Five device tables in the
  decoded data at 0x80200000 point to it, and three MIDI interface records use
  it as the interface name. The short name "L6max" is a pointer five bytes
  into the same string, at 0x800cca6b.
- At 0xc1c8c, which is 0x800c1a8c. This is the model table's entry for this
  mixer. The function at 0x800125e8 returns it, and the USB audio profile
  copies it into a 32-byte field of a struct at 0x804eacb0.

The first test image changed the second copy, and a computer still showed the
old name. `tools/firmware/build_roundtrip.py` now changes the letter m of the
first copy, at 0xccc6d, so the name becomes "ZOOM L6Max".

The other USB strings are in the same cluster. "ZOOM CORPORATION" is at
0x800cc9fb, "ZOOM L6max MIDI Interface" at 0x800cca0c, "L6max MIDI I/O Port"
at 0x800cca26 and "L6max Mixer Control Port" at 0x800cca3a.

## The version string

"0110" is in two trailers, at 0x1a31fc (MAIN's trailer) and 0x1a81fc (the
package's last trailer). The panel image has its own version, "0100" at
0x1a71fc.

The field is four characters. The firmware reads three installed versions from
flash. The boot version is at 0x4fffc, the system version at 0x1f7ffc and the
panel version at 0x1f6ffc. The function at 0x8005dfe0 formats them into three
six-byte strings at 0x8020aa80 (boot), 0x8020aa86 (system) and 0x8020aa8c
(panel). When the first character is '0', the string is the other three with a
dot after the first, so "0110" shows as "1.10". When it is not, the string is
all four with a dot in the middle. The characters are copied as they are, so a
letter shows as a letter. `docs/flash-dump.md` has the values a mixer holds.

The system version string is used in three places. The Firmware page's draw
function, 0x80039448, copies it into an eight-byte buffer at 0x80039486. A
"Version: %s" message uses it at 0x80006b78. The update screen uses it at
0x8000ac2a. A separate formatter at 0x8000aac8 shows the version of a
firmware file on the card.

## What the two firmwares share

About 1,000 of the L6's 1,300 strings are in the L6max image, including the
task and module names `RecPlayCtl`, `SamplerFileAccess` and
`StreamUpdateRecStream`. About 47% of the L6's instructions line up one to one
with L6max instructions. `tools/firmware/map_l6_to_l6max.py` does that
lining-up and writes `tools/firmware/l6_to_l6max_map.json`.
