# The L6max bootloader

What the bootloader in `Reference/FLASH.BIN` does, read from the dump taken on
13 December 2026. `docs/flash-dump.md` says what else the dump holds. The
addresses are the bootloader's own, which are not MAIN's addresses.
`tools/firmware/inspect_boot.py` prints them from the dump and disassembles
any of them.

## Where it is

The first 0x50000 bytes of the flash hold two images.

| Image | Flash | Runs at | Entry |
|---|---|---|---|
| First stage | 0x00000 to 0x90ff | 0x2020bc00 | 0x2020e015 |
| Bootloader | 0x10000 to 0x4ffbf | 0x81d8f000 | 0x81d8f415 |

The first stage is the image the chip boots. Its header at flash 0x1000 names
the entry 0x2020e015 and the load address 0x2020bc00.

The bootloader starts with a vector table at flash 0x10000, with stack pointer
0x20208000 and reset handler 0x81d8f415. Its code uses addresses from
0x81d8f000 up, so it runs in SDRAM at that address. Its length, 0x3ffc0, is at
flash 0x4fff8 and its version, "0100", at 0x4fffc.

The bootloader has its own start-up code, file system, flash driver and tasks.
Its tasks are Main, EventPort, LedCycle, CPU_ADC, two storage tasks, a timer
task and IDLE. Every direct call in it goes to an address inside 0x81d8f000 to
0x81dcefc0, so it never calls into MAIN.

## What it does at power-on

The Main task starts, sets up the flash driver and samples the keys. It then
enters its boot state, and that state's entry function, 0x81d90638, makes the
boot decision. The decision runs these steps.

1. It mounts the card.
2. It reads the card-detect key. With no card, the reason is 3.
3. It reads the card's mount status. If the mount failed, the reason is 3 or 4.
4. It opens `A:\L6max.BIN`. With no file, the reason is 5.
5. It reads the flags byte at file offset 0x60 and the hardware mask at 0x64.
   With flags 0, the reason is 6. With a mask that lacks this unit's bit, the
   reason is 1.
6. For each component the flags select, it updates the flash from the file.
   The reason is 6 if the check fails, 7 if the erase fails, 8 if the write
   fails, 9 if the verify fails, and 0 if all of them passed.
7. With reason 0, 1, 3, 4, 5, 6 or 7, it checks the marker. If the marker is
   good, it starts MAIN. If not, it goes to its update state.
8. With reason 8 or 9, it goes to its update state.

In the update state the bootloader stays in its own loop. It waits for
PLAY/STOP to be released and does not start MAIN.

The mixer takes these steps only when PLAY/STOP is held. On 14 December 2026
it had a valid `L6max.BIN` on the card and was powered on without a key held.
It started on the firmware it already had. With the key held it flashed the
file. The code that gates the update on the key has not been found.

## The keys

The bootloader reads the keys itself, through GPIO pins. The key word is at
0x81e892c8, and a bit is 0 while its key is held.

| Bit | Pin | Read by |
|---|---|---|
| 0 | GPIO2_IO25 | 0x81d95530 |
| 1 | GPIO1_IO20 | 0x81d95528 |
| 2 | GPIO5_IO00 | 0x81d95548 |
| 3 | GPIO2_IO28 | 0x81d95550 |

The port table at 0x81dc4e84 holds GPIO1 at 0x401b8000, GPIO2 at 0x401bc000
and GPIO5 at 0x400c0000. The L6's notes name GPIO2_IO25 as PLAY/STOP and
GPIO2_IO28 as card detect. The L6max bootloader reads GPIO2_IO28 as the card
detect, which is the key it checks before it opens the file. It reads
GPIO2_IO25 as the key that makes it send itself a message.

The Main task samples the keys before the boot decision. The EventPort task
polls them every 16 ms. When PLAY/STOP is pressed, EventPort arms a timer, and
when the timer fires with the key still held, the bootloader sends itself a
message. In the boot state that message reaches a decision call that returns
without doing anything.

I could not find a path in the bootloader where PLAY/STOP starts the update.
The decision function I read has no key check in it. The first stage has a
function at 0x20212110 that maps GPIO addresses to port numbers, so it reads
pins as well, and the gate may be there.

## The update from the card

The flags byte at file offset 0x60 selects the components. Bit 0 is the
bootloader, described by the BOOT descriptor at 0x68, whose offset is at 0x6c
and length at 0x70. Bit 1 is the system, described by the MAIN descriptor at
0x74, whose offset is at 0x78 and length at 0x7c. Zoom's package and every
image this project builds have flags 0x02, which is the system alone.

For each selected component the bootloader runs four steps, in this order.

1. **Check**, 0x81d900e8. The 256-byte header at the component's offset must
   start with "L6max Main Data" for the system or "L6max Boot Data" for the
   bootloader. The big-endian sum at header + 0xfc must equal the sum of the
   component's bytes.
2. **Erase**, 0x81d900a8. For the system it erases the 4 KiB sector at
   0x1f7000, which holds the marker, and then 0x50000 for the component's
   length less 0x100. For the bootloader it erases from 0.
3. **Write**, 0x81d8ffb8. It reads the file from the component's offset plus
   0x100 and programs it from 0x50000 for the system or 0 for the bootloader,
   in 0x8000-byte pieces, all but the last piece.
4. **Verify**, 0x81d90278. It reads the flash back and compares every piece
   with the file. Then it writes the last piece, which holds the marker, and
   compares that too.

The erase primitive, 0x81d908d0, needs a start that is a multiple of 4 KiB and
refuses a range that passes 0x200000. It erases 4 KiB sectors and whole 64 KiB
blocks. The program primitive is 0x81d90e18 and the read primitive 0x81d90d48.

## Starting MAIN

The function at 0x81d8fd18 is the only place that starts MAIN. It reads the
length from flash 0x1f7ff8, copies that many bytes from flash 0x50000 to
0x80000000, switches to the main stack, disables the interrupts, turns the
caches off if they are on, sets the vector table to 0x80000000 and calls the
reset handler at 0x80000004. It does not check MAIN's checksum, version or
signature.

## The marker

Before it starts MAIN, the bootloader reads 0x30 bytes at flash 0x1f7fc0 and
four bytes at 0x1f7ffc. The function is 0x81daebd8. The first four bytes must
be "(c) ", the 39 bytes at 0x1f7fc8 must be
" ZOOM CORPORATION. All Rights Reserved.", and the four bytes at 0x1f7ffc must
be printable. The update erases the marker's sector first and writes it last,
so an update that was cut off leaves the marker bad.

## What this means for recovery

- **The bootloader reads the keys itself, before MAIN runs.** MAIN is started
  only from the bootloader's decision, so a MAIN that hangs or crashes cannot
  stop the bootloader from reading the keys or the card.
- **The update writes the system region only, for the images this project
  builds.** Their flags byte is 0x02, so the erase, the write and the verify
  stay inside 0x50000 to 0x1f8000. The first 0x50000 bytes are written only
  for a package whose flags byte has bit 0 set.
- **The update path is the bootloader's own.** Its file system, flash driver
  and tasks are in the bootloader image, and no direct call leaves it.
- **A file that is refused does not stop MAIN.** A bad checksum gives reason
  6. With a good marker the bootloader starts MAIN as it is. With a bad
  marker, which is what an interrupted update leaves, it goes to its update
  state and stays there until the power is cycled.
- **A valid file on the card and PLAY/STOP held puts the system right.** The
  bootloader erases the system region, writes the file and verifies it,
  whatever MAIN was before. The mixer did this on 13 and 14 December 2026.

## What was not established

- The code that gates the update on PLAY/STOP. The mixer needs the key held,
  and the bootloader's decision function has no key check in the part I read.
- What the update state shows after an error, beyond waiting for PLAY/STOP to
  be released. The strings "FW UPDT" and "FW UPDT ERR" are in the image.
