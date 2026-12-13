#!/usr/bin/env python3
"""Run the label image's loader record and its hook in an emulator.

  python tests/emulation/verify_label.py [release/label/L6max.BIN]

What it checks:

1. The loader's own loop runs the audio copy and the two records after it,
   and then the new record. The routine is at 0x800f5000 afterwards, and the
   audio code is where the stock copy puts it. The four zero records are left
   out. They fill other regions, which would need about 60 MB of emulated
   memory, and they do not touch the routine or the audio code.
2. With the stock image, the call at 0x80039486 leaves "1.10" in the Firmware
   page's text buffer. With the label image, the same call leaves "1.10c".

The page's formatter takes its "%s" from the image. This test keeps a copy of
those bytes in emulated RAM and passes that address instead, because Unicorn
on some hosts reports a mapped image page as unmapped. When that happens the
test builds a fresh machine and runs the call again, up to five times.
"""
import struct, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/firmware'))
import l6max_image as image
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UcError
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R4, UC_ARM_REG_R5,
                               UC_ARM_REG_R8, UC_ARM_REG_LR, UC_ARM_REG_SP)

LOOP = 0x80000908            # the body of the loader's loop
LOOP_EXIT = 0x8000091a       # where the loop falls through when it is done
TABLE = image.SCATTER_TABLE
BUFFER = 0x202b1000          # stands in for the Firmware page's text buffer
VERSION = 0x202b1010         # stands in for the installed version string
FORMAT = 0x202b1020          # the page's "%s"
STACK = 0x202b0000
CANARY = b'\xa5' * 8
ATTEMPTS = 5


def machine(data):
    uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    uc.mem_map(0x80000000, 0x110000)      # the loaded image
    uc.mem_map(0x20000000, 0x2c0000)      # RAM, up to the end of the audio regions
    uc.mem_write(image.LOAD_BASE, image.main_image(data))
    uc.reg_write(UC_ARM_REG_SP, STACK)
    return uc


def run_records(uc, first, end):
    """The loader's loop from record `first` up to the record at `end`."""
    uc.reg_write(UC_ARM_REG_R4, first)
    uc.reg_write(UC_ARM_REG_R5, end)
    uc.reg_write(UC_ARM_REG_LR, LOOP_EXIT | 1)
    uc.emu_start(LOOP | 1, LOOP_EXIT, count=20_000_000)


def run_loader(uc, data):
    """Run the audio copy and any record this image adds; check what the loader left."""
    run_records(uc, TABLE + 16 * 4, TABLE + 16 * 7)
    audio = bytes(uc.mem_read(image.AUDIO_DEST, image.AUDIO_LENGTH))
    if audio != image.audio_code(data):
        raise SystemExit('the audio copy did not put the audio code where the stock table says')
    table_end = image.u32(data, image.offset_of(image.SCATTER_END_LITERAL))
    if table_end == image.SCATTER_TABLE_END:
        return                      # the stock table, with nothing added
    record = struct.unpack_from('<4I', data, image.offset_of(image.SCATTER_TABLE_END))
    routine = bytes(data[image.offset_of(record[0]):image.offset_of(record[0]) + record[2]])
    if record[1] != 0x800f5000 or record[3] != image.COPY:
        raise SystemExit(f'the new loader record is not the planned one: {record}')
    if bytes(uc.mem_read(record[1], record[2])) == routine:
        raise SystemExit('the routine is in place before its record has run')
    run_records(uc, image.SCATTER_TABLE_END, table_end)
    if bytes(uc.mem_read(record[1], record[2])) != routine:
        raise SystemExit('the loader did not put the routine at its place')
    if bytes(uc.mem_read(image.AUDIO_DEST, image.AUDIO_LENGTH)) != audio:
        raise SystemExit('the new record changed the audio code')


def run_page_call(uc):
    """The Firmware page's call at 0x80039486, with the arguments the page gives it."""
    uc.mem_write(BUFFER, b'1.10\x00' + bytes(3))       # the page's eight-byte text buffer
    uc.mem_write(BUFFER + 8, CANARY)                   # whatever follows it must not change
    uc.mem_write(VERSION, b'1.10\x00')
    uc.mem_write(FORMAT, b'%s\x00')
    uc.reg_write(UC_ARM_REG_SP, STACK)
    uc.reg_write(UC_ARM_REG_R0, BUFFER)
    uc.reg_write(UC_ARM_REG_R8, BUFFER)
    uc.reg_write(UC_ARM_REG_R1, FORMAT)
    uc.reg_write(UC_ARM_REG_R2, VERSION)
    uc.reg_write(UC_ARM_REG_LR, 0x8003948a | 1)
    uc.emu_start(0x80039486 | 1, 0x8003948a, count=2_000_000)
    if bytes(uc.mem_read(BUFFER + 8, len(CANARY))) != CANARY:
        raise SystemExit('the call wrote past the end of the text buffer')
    return bytes(uc.mem_read(BUFFER, 8))


def page_call(data):
    """The loader, then the page call; retried when the emulator loses a mapped page."""
    for attempt in range(ATTEMPTS):
        uc = machine(data)
        run_loader(uc, data)
        try:
            return run_page_call(uc), attempt + 1
        except UcError as error:
            if 'UNMAPPED' not in str(error):
                raise
    raise SystemExit(f'the page call did not run to the end in {ATTEMPTS} attempts')


def main():
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / 'release/label/L6max.BIN'
    data = path.read_bytes()
    if image.stored_checksum(data) != image.checksum(data):
        raise SystemExit(f'{path}: the checksum does not match')
    if data[image.offset_of(0x80039486):image.offset_of(0x80039486) + 4] == image.load()[image.offset_of(0x80039486):image.offset_of(0x80039486) + 4]:
        raise SystemExit(f'{path}: the page call is still the stock one')

    got, attempts = page_call(image.load())
    if not got.startswith(b'1.10\x00'):
        raise SystemExit(f'stock: the page call left {got!r} in the buffer')
    print(f'stock: the page call leaves "1.10" (attempt {attempts})')

    got, attempts = page_call(data)
    if got != b'1.10c\x00' + bytes(2):
        raise SystemExit(f'label: the page call left {got!r} in the buffer')
    print(f'label: the page call leaves "1.10c" (attempt {attempts})')
    print('loader: the routine is at 0x800f5000 and the audio code is unchanged')


if __name__ == '__main__':
    main()
