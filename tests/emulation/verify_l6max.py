#!/usr/bin/env python3
"""Run the release image's loader records, its patch sites and its Firmware page hook in an emulator.

  python tests/emulation/verify_l6max.py [release/l6max/L6max.BIN]

What it checks:

1. The loader's own loop runs the audio record, the two records after it and
   then the two records the image adds. The audio code at 0x20220000 is the
   stock audio code with the two limiter call sites changed and nothing else,
   the audio decode reads nothing from the place of the added code, the added
   code is where the build linked it, and its globals are zero.
2. Every site in MAIN is a branch or a call into the added code, and each
   added routine starts where the build's symbols say.
3. The Firmware page's call at 0x80039486 leaves "1.10c" in the page's text
   buffer.

The added code is linked again here, so the check does not take the build's
word for what the image holds. The page's formatter takes its "%s" from the
image. This test keeps a copy of those bytes in emulated RAM and passes that
address instead, because Unicorn on some hosts reports a mapped image page as
unmapped. When that happens the test builds a fresh machine and runs again, up
to five times.
"""
import struct, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/firmware'))
import build_l6max
import l6max_image as image
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_MEM_READ, UcError
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R4, UC_ARM_REG_R5,
                               UC_ARM_REG_R8, UC_ARM_REG_LR, UC_ARM_REG_SP)
from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB, CS_MODE_MCLASS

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


def run_loader(uc, data, stock, layout, code_start):
    """Run the audio record and the two after it, then the two this image adds."""
    read = []
    watch = uc.hook_add(UC_HOOK_MEM_READ, lambda uc, access, address, size, value, _: read.append(address),
                        begin=image.AUDIO_SOURCE, end=image.AUDIO_SOURCE + image.AUDIO_LENGTH)
    run_records(uc, TABLE + 16 * 4, TABLE + 16 * 5)
    uc.hook_del(watch)
    if max(read) >= code_start:
        raise SystemExit(f'the audio decode read {max(read):#x}, which is in the place of the added code')
    run_records(uc, TABLE + 16 * 5, TABLE + 16 * 7)
    expected = bytearray(image.audio_code(stock))
    for patch in layout.audio_patches:
        raw = bytes.fromhex(patch['patch'])
        expected[patch['site'] - image.AUDIO_DEST:patch['site'] - image.AUDIO_DEST + len(raw)] = raw
    audio = bytes(uc.mem_read(image.AUDIO_DEST, image.AUDIO_LENGTH))
    if audio != bytes(expected):
        raise SystemExit('the audio decode did not put the audio code with its two limiter sites where the table says')
    code_record = struct.unpack_from('<4I', data, image.offset_of(build_l6max.RECORD_CODE))
    globals_record = struct.unpack_from('<4I', data, image.offset_of(build_l6max.RECORD_GLOBALS))
    if code_record != (layout.packed_code_start, code_start, len(layout.code), image.DECODE):
        raise SystemExit(f'the record for the added code is not the planned one: {code_record}')
    if globals_record != (0, layout.globals_start, layout.globals_size, image.ZERO):
        raise SystemExit(f'the record for the globals is not the planned one: {globals_record}')
    if image.u32(data, image.offset_of(image.SCATTER_END_LITERAL)) != build_l6max.NEW_TABLE_END:
        raise SystemExit("the loader table's end pointer does not take in the two new records")
    if bytes(uc.mem_read(code_start, len(layout.code))) == layout.code:
        raise SystemExit('the added code is in place before its record has run')
    run_records(uc, TABLE + 16 * 11, TABLE + 16 * 13)
    if bytes(uc.mem_read(code_start, len(layout.code))) != layout.code:
        raise SystemExit('the loader did not put the added code at its place')
    if bytes(uc.mem_read(layout.globals_start, layout.globals_size)) != bytes(layout.globals_size):
        raise SystemExit('the loader did not zero the globals')
    if bytes(uc.mem_read(image.AUDIO_DEST, image.AUDIO_LENGTH)) != audio:
        raise SystemExit('the new records changed the audio code')
    return audio


def check_sites(data, layout, code_start):
    """Each site in MAIN reaches the routine the build's symbols name."""
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB | CS_MODE_MCLASS)
    for patch in layout.main_patches:
        site, raw = patch['site'], bytes.fromhex(patch['patch'])
        if bytes(data[image.offset_of(site):image.offset_of(site) + len(raw)]) != raw:
            raise SystemExit(f"{patch['name']}: the image does not hold the patch the build planned")
        decoded = list(md.disasm(raw, site))
        target = layout.names[patch['symbol']] & ~1
        want = ('b.w' if patch['kind'] == 'branch' else 'bl', f'#{target:#x}')
        if (decoded[0].mnemonic, decoded[0].op_str) != want:
            raise SystemExit(f"{patch['name']}: the site at {site:#x} does not reach {patch['symbol']}")
        if len(raw) == 6 and (decoded[1].mnemonic, decoded[1].op_str) != ('nop', ''):
            raise SystemExit(f"{patch['name']}: the padding after the branch is not a nop")
    for name in ('sa_ramp', 'sa_mono_pan', 'sa_balance', 'sa_reset', 'startup_register', 'main_receive', 'key_hook',
                 'panel_draw', 'label_hook'):
        if not code_start <= layout.names[name] & ~1 < code_start + len(layout.code):
            raise SystemExit(f'{name} is not inside the added code')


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


def scenario(data, stock, layout, code_start):
    for attempt in range(ATTEMPTS):
        uc = machine(data)
        try:
            run_loader(uc, data, stock, layout, code_start)
            label = run_page_call(uc)
        except UcError as error:
            if 'UNMAPPED' not in str(error):
                raise
            continue
        return label, attempt + 1
    raise SystemExit(f'the scenario did not run to the end in {ATTEMPTS} attempts')


def main():
    diagnostic = '--diagnostic' in sys.argv[1:]
    arguments = [a for a in sys.argv[1:] if not a.startswith('--')]
    name = 'L6max-diag.BIN' if diagnostic else 'L6max.BIN'
    path = Path(arguments[0]) if arguments else ROOT / 'release/l6max' / name
    data = path.read_bytes()
    stock = image.load()
    if image.stored_checksum(data) != image.checksum(data):
        raise SystemExit(f'{path}: the checksum does not match')
    layout = build_l6max.plan(stock, diagnostic)
    code_start = build_l6max.CODE_START
    check_sites(data, layout, code_start)
    label, attempt = scenario(data, stock, layout, code_start)
    if label != LABEL:
        raise SystemExit(f'the page call left {label!r} in the buffer')
    print(f'loader: the audio code is the stock one with its two limiter sites, the added code is at {code_start:#x} '
          f'and its globals are zero')
    print(f'sites: {len(layout.main_patches)} in MAIN and {len(layout.audio_patches)} in the audio code reach the added code')
    print(f'page call: "1.10c" (attempt {attempt})')


if __name__ == '__main__':
    main()
