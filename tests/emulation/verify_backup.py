#!/usr/bin/env python3
"""Run the backup image's loader records and its hook in an emulator.

  python tests/emulation/verify_backup.py [release/backup/L6max.BIN]

What it checks:

1. The loader's own loop runs the audio record, the two records after it and
   then the two records this image adds. The audio code at 0x20220000 is the
   stock audio code, the audio decode reads nothing from the place of the
   added code, the added code is where the build linked it, and its globals
   are zero.
2. The Firmware page's call at 0x80039486 leaves "1.10c" in the page's text
   buffer. With the stock file calls and the flash read replaced by stubs,
   the call also opens A:\\FLASH.BIN, reads the flash in 256-byte pieces,
   writes 512 pieces of 4096 bytes and closes the file. The bytes written are
   the flash, and every cache line of a piece is cleaned after the last read
   of that piece and before the write.
3. A second call makes no file call and reads no flash. The exception is a
   card on which the file cannot be made. Then the next call tries again.
4. With the file already on the card, the routine opens it, closes it and
   writes nothing.
5. When a flash read fails and when a write fails, the routine stops and
   closes what it opened.

The added code is linked again here, so the check does not take the build's
word for what the image holds. The page's formatter takes its "%s" from the
image. This test keeps a copy of those bytes in emulated RAM and passes that
address instead, because Unicorn on some hosts reports a mapped image page as
unmapped. When that happens the test builds a fresh machine and runs the
scenario again, up to five times.
"""
import struct, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/firmware'))
import build_backup
import l6max_image as image
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE, UcError
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R4,
                               UC_ARM_REG_R5, UC_ARM_REG_R8, UC_ARM_REG_LR, UC_ARM_REG_SP)

LOOP = 0x80000908            # the body of the loader's loop
LOOP_EXIT = 0x8000091a       # where the loop falls through when it is done
TABLE = image.SCATTER_TABLE
HOOK = 0x80039486            # the Firmware page's call to the formatter
BUFFER = 0x202b1000          # stands in for the Firmware page's text buffer
VERSION = 0x202b1010         # stands in for the installed version string
FORMAT = 0x202b1020          # the page's "%s"
STACK = 0x202b0000
CANARY = b'\xa5' * 8
LABEL = b'1.10c\x00' + bytes(2)
ATTEMPTS = 5
FLASH_SIZE = 0x200000
PIECE = 4096
CHUNK = 256
PATH = 'A:\\FLASH.BIN'
HANDLE = 0x5a5a0001
OPEN, WRITE, CLOSE, FLASH_READ = 0x800771a0, 0x800795c8, 0x800733e0, 0x80021a30
CACHE = 0xe000ef70           # clean and invalidate the cache line at an address


def flash_image():
    """Two megabytes in which every 256-byte chunk differs from the others."""
    return b''.join(bytes((chunk + 3 * i) & 0xff for i in range(CHUNK)) for chunk in range(FLASH_SIZE // CHUNK))


class Card:
    """The card and the flash as the routine sees them, through stubs at the stock calls.

    A flash read fills its destination the way a driver that goes round the
    cache does, so the stub remembers when each read happened. A write checks
    that every line of the piece was cleaned after the last read.
    """

    def __init__(self, uc, flash, exists=False, writable=True, fail_read=None, fail_write=None):
        self.uc = uc
        self.flash = flash
        self.exists = exists
        self.writable = writable
        self.fail_read = fail_read
        self.fail_write = fail_write
        self.opens = []           # (mode, size, path)
        self.reads = []           # (offset, destination, length)
        self.writes = []          # the bytes of each piece
        self.closes = []          # handles
        self.cleaned = {}         # cache line -> when it was cleaned
        self.problems = []
        self.clock = 0
        self.last_fill = 0

    def counts(self):
        return len(self.opens), len(self.reads), len(self.writes), len(self.closes)

    def stub(self, uc, address, size, _):
        if address == OPEN:
            self.open()
        elif address == WRITE:
            self.write()
        elif address == CLOSE:
            self.close()
        elif address == FLASH_READ:
            self.read()

    def clean(self, uc, access, address, size, value, _):
        self.clock += 1
        self.cleaned[value] = self.clock

    def open(self):
        uc = self.uc
        handle, path, mode, size = (uc.reg_read(r) for r in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3))
        name = bytes(uc.mem_read(path, 2 * (len(PATH) + 1))).decode('utf-16le').split('\x00')[0]
        self.opens.append((mode, size, name))
        if name != PATH or mode not in (0, 0x102):
            self.problems.append(f'the routine opened {name!r} with mode {mode:#x}')
            result = 1
        elif mode == 0:
            result = 0 if self.exists else 1
        else:
            result = 0 if self.writable else 1
        if not result:
            uc.mem_write(handle, struct.pack('<I', HANDLE))
        uc.reg_write(UC_ARM_REG_R0, result)

    def read(self):
        uc = self.uc
        offset, dest, length = (uc.reg_read(r) for r in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2))
        if not dest or offset + length > len(self.flash) or offset == self.fail_read:
            uc.reg_write(UC_ARM_REG_R0, 0xffffffff)
            return
        uc.mem_write(dest, self.flash[offset:offset + length])
        self.clock += 1
        self.last_fill = self.clock
        self.reads.append((offset, dest, length))
        uc.reg_write(UC_ARM_REG_R0, 0)

    def write(self):
        uc = self.uc
        handle, buffer, length, got = (uc.reg_read(r) for r in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3))
        if handle != HANDLE:
            self.problems.append(f'the routine wrote to the handle {handle:#x}')
        if length != PIECE:
            self.problems.append(f'the routine wrote {length} bytes at once')
        if len(self.writes) == self.fail_write:
            uc.mem_write(got, struct.pack('<I', 0))
            uc.reg_write(UC_ARM_REG_R0, 1)
            return
        for line in range(buffer & ~31, buffer + length, 32):
            if self.cleaned.get(line, 0) <= self.last_fill:
                self.problems.append(f'the cache line {line:#x} was not cleaned after the last flash read')
                break
        uc.mem_write(got, struct.pack('<I', length))
        self.writes.append(bytes(uc.mem_read(buffer, length)))
        uc.reg_write(UC_ARM_REG_R0, 0)

    def close(self):
        self.closes.append(self.uc.reg_read(UC_ARM_REG_R0))
        self.uc.reg_write(UC_ARM_REG_R0, 0)


def machine(data):
    uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    uc.mem_map(0x80000000, 0x110000)      # the loaded image
    uc.mem_map(0x20000000, 0x2c0000)      # RAM, up to the end of the audio regions
    uc.mem_map(0xE000E000, 0x1000)        # the cache maintenance register
    uc.mem_write(image.LOAD_BASE, image.main_image(data))
    uc.reg_write(UC_ARM_REG_SP, STACK)
    return uc


def run_records(uc, first, end):
    """The loader's loop from record `first` up to the record at `end`."""
    uc.reg_write(UC_ARM_REG_R4, first)
    uc.reg_write(UC_ARM_REG_R5, end)
    uc.reg_write(UC_ARM_REG_LR, LOOP_EXIT | 1)
    uc.emu_start(LOOP | 1, LOOP_EXIT, count=20_000_000)


def run_loader(uc, data, stock, layout):
    """Run the audio record and the two after it, then the two this image adds."""
    read = []
    watch = uc.hook_add(UC_HOOK_MEM_READ, lambda uc, access, address, size, value, _: read.append(address),
                        begin=image.AUDIO_SOURCE, end=image.AUDIO_SOURCE + image.AUDIO_LENGTH)
    run_records(uc, TABLE + 16 * 4, TABLE + 16 * 5)
    uc.hook_del(watch)
    if max(read) >= layout.code_start:
        raise SystemExit(f'the audio decode read {max(read):#x}, which is in the place of the added code')
    run_records(uc, TABLE + 16 * 5, TABLE + 16 * 7)
    audio = bytes(uc.mem_read(image.AUDIO_DEST, image.AUDIO_LENGTH))
    if audio != image.audio_code(stock):
        raise SystemExit('the audio decode did not put the stock audio code where the stock table says')
    code_record = struct.unpack_from('<4I', data, image.offset_of(build_backup.RECORD_CODE))
    globals_record = struct.unpack_from('<4I', data, image.offset_of(build_backup.RECORD_GLOBALS))
    if code_record != (layout.packed_code_start, layout.code_start, len(layout.code), image.DECODE):
        raise SystemExit(f'the record for the added code is not the planned one: {code_record}')
    if globals_record != (0, layout.globals_start, layout.globals_size, image.ZERO):
        raise SystemExit(f'the record for the globals is not the planned one: {globals_record}')
    if image.u32(data, image.offset_of(image.SCATTER_END_LITERAL)) != build_backup.NEW_TABLE_END:
        raise SystemExit("the loader table's end pointer does not take in the two new records")
    if bytes(uc.mem_read(layout.code_start, len(layout.code))) == layout.code:
        raise SystemExit('the added code is in place before its record has run')
    run_records(uc, TABLE + 16 * 11, TABLE + 16 * 13)
    if bytes(uc.mem_read(layout.code_start, len(layout.code))) != layout.code:
        raise SystemExit('the loader did not put the added code at its place')
    if bytes(uc.mem_read(layout.globals_start, layout.globals_size)) != bytes(layout.globals_size):
        raise SystemExit('the loader did not zero the globals')
    if bytes(uc.mem_read(image.AUDIO_DEST, image.AUDIO_LENGTH)) != audio:
        raise SystemExit('the new records changed the audio code')


def install(uc, stubs):
    """Put a return at each stock call the added code makes, and watch the cache register."""
    for address in (OPEN, WRITE, CLOSE, FLASH_READ):
        uc.mem_write(address, b'\x70\x47')                       # bx lr
    uc.hook_add(UC_HOOK_CODE, stubs.stub, begin=FLASH_READ, end=WRITE + 2)
    uc.hook_add(UC_HOOK_MEM_WRITE, stubs.clean, begin=CACHE, end=CACHE + 4)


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
    uc.emu_start(HOOK | 1, 0x8003948a, count=20_000_000)
    if bytes(uc.mem_read(BUFFER + 8, len(CANARY))) != CANARY:
        raise SystemExit('the call wrote past the end of the text buffer')
    return bytes(uc.mem_read(BUFFER, 8))


def scenario(data, stock, layout, flash, again=False, **card):
    """A fresh machine, the loader, then the page call twice. Returns the stubs and the buffers.

    With `again`, the second call is expected to try the backup again.
    """
    for attempt in range(ATTEMPTS):
        uc = machine(data)
        try:
            run_loader(uc, data, stock, layout)
            stubs = Card(uc, flash, **card)
            install(uc, stubs)
            first = run_page_call(uc)
            before = stubs.counts()
            second = run_page_call(uc)
        except UcError as error:
            if 'UNMAPPED' not in str(error):
                raise
            continue
        if stubs.problems:
            raise SystemExit('; '.join(stubs.problems))
        if not again and stubs.counts() != before:
            raise SystemExit('the second call made a file call or read the flash again')
        return stubs, first, second, uc, attempt + 1
    raise SystemExit(f'the scenario did not run to the end in {ATTEMPTS} attempts')


def main():
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / 'release/backup/L6max.BIN'
    data = path.read_bytes()
    stock = image.load()
    if image.stored_checksum(data) != image.checksum(data):
        raise SystemExit(f'{path}: the checksum does not match')
    if data[image.offset_of(HOOK):image.offset_of(HOOK) + 4] == stock[image.offset_of(HOOK):image.offset_of(HOOK) + 4]:
        raise SystemExit(f'{path}: the page call is still the stock one')
    layout = build_backup.plan(stock)
    flash = flash_image()

    stubs, first, second, uc, attempt = scenario(data, stock, layout, flash)
    if first != LABEL or second != LABEL:
        raise SystemExit(f'the page call left {first!r} and then {second!r} in the buffer')
    if stubs.opens != [(0, 0x100, PATH), (0x102, 0x180, PATH)]:
        raise SystemExit(f'the routine opened the file like this: {stubs.opens}')
    reads = [(offset, layout.piece + offset % PIECE, CHUNK) for offset in range(0, FLASH_SIZE, CHUNK)]
    if stubs.reads != reads:
        raise SystemExit(f'the routine made {len(stubs.reads)} flash reads, which are not 8192 reads of 256 bytes in order')
    if len(stubs.writes) != FLASH_SIZE // PIECE or b''.join(stubs.writes) != flash:
        raise SystemExit(f'the routine wrote {len(stubs.writes)} pieces, which are not the flash')
    if stubs.closes != [HANDLE]:
        raise SystemExit(f'the routine closed {stubs.closes}')
    if set(stubs.cleaned) != set(range(layout.piece, layout.piece + PIECE, 32)):
        raise SystemExit('the routine cleaned cache lines outside the piece buffer')
    if bytes(uc.mem_read(layout.state, 1)) != b'\x01':
        raise SystemExit('the routine did not leave its state behind')
    if bytes(uc.mem_read(layout.piece, PIECE)) != flash[-PIECE:]:
        raise SystemExit('the piece buffer does not hold the last piece of the flash')
    print(f'loader: the audio code is the stock one, the added code is at {layout.code_start:#x} and its globals are zero')
    print(f'page call: "1.10c", then 8192 flash reads and 512 writes of 4096 bytes, which are the flash (attempt {attempt})')
    print('second call: no file call and no flash read')

    stubs, first, _, _, _ = scenario(data, stock, layout, flash, exists=True)
    if first != LABEL or stubs.opens != [(0, 0x100, PATH)] or stubs.closes != [HANDLE] or stubs.writes or stubs.reads:
        raise SystemExit('with the file already on the card the routine did something else')
    print('file already on the card: opened and closed, nothing read and nothing written')

    stubs, first, _, _, _ = scenario(data, stock, layout, flash, again=True, writable=False)
    opened = [(0, 0x100, PATH), (0x102, 0x180, PATH)] * 2
    if first != LABEL or stubs.opens != opened or stubs.closes or stubs.writes or stubs.reads:
        raise SystemExit('when the file cannot be made the routine did something else')
    print('file cannot be made: nothing read and nothing written, and the next call tries again')

    stubs, first, _, _, _ = scenario(data, stock, layout, flash, fail_read=0x800)
    if first != LABEL or len(stubs.reads) != 8 or stubs.writes or stubs.closes != [HANDLE]:
        raise SystemExit('when a flash read fails the routine did something else')
    print('flash read fails: the piece is not written and the file is closed')

    stubs, first, _, _, _ = scenario(data, stock, layout, flash, fail_write=2)
    if first != LABEL or len(stubs.writes) != 2 or stubs.closes != [HANDLE]:
        raise SystemExit('when a write fails the routine did something else')
    print('write fails: the routine stops and closes the file')


if __name__ == '__main__':
    main()
