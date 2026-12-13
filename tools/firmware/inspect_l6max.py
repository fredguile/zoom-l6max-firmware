#!/usr/bin/env python3
"""Print what is in Zoom's L6max v1.10 package. Read-only; it writes nothing.

  python tools/firmware/inspect_l6max.py                       the layout
  python tools/firmware/inspect_l6max.py --code 0x80000400 40  disassemble MAIN at an address
  python tools/firmware/inspect_l6max.py --audio 0x20220000 40 disassemble the audio code
"""
import argparse, hashlib, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import l6max_image as image


def text(data, offset, length):
    return data[offset:offset + length].decode('ascii', 'replace').rstrip('\x00 ')


def layout(data):
    u32 = image.u32
    out = []
    add = out.append
    add(f'file            {image.STOCK.relative_to(image.ROOT)}')
    add(f'size            {len(data):#x} bytes ({len(data)})')
    add(f'sha256          {hashlib.sha256(data).hexdigest()}')
    add('')
    add('package header')
    add(f'  name          {text(data, 0, 0x20)}')
    add(f'  flags         {u32(data, image.FLAGS):#x}')
    add(f'  hardware mask {u32(data, image.HARDWARE_MASK):#x}')
    add(f'  BOOT          offset {u32(data, 0x6c):#x}, length {u32(data, 0x70):#x}')
    add(f'  MAIN          offset {u32(data, 0x78):#x}, length {u32(data, 0x7c):#x}')
    add(f'  component     {text(data, image.COMPONENT_HEADER, 0x20)}')
    add(f'  checksum      stored {image.stored_checksum(data):#010x}, byte sum {image.checksum(data):#010x}, '
        f'{"match" if image.stored_checksum(data) == image.checksum(data) else "MISMATCH"}')
    add('')
    add('MAIN')
    add(f'  file          {image.MAIN_OFFSET:#x}..{image.MAIN_END:#x}')
    add(f'  loaded to     {image.LOAD_BASE:#x}..{image.LOAD_BASE + image.MAIN_LENGTH:#x} ({image.MAIN_LENGTH:#x} bytes)')
    add(f'  span ends     {image.MAIN_TRAILER + 8:#x} (length {u32(data, image.MAIN_TRAILER):#x}, version {text(data, image.MAIN_TRAILER + 4, 4)})')
    add(f'  initial SP    {u32(data, image.MAIN_OFFSET):#010x}')
    add(f'  reset vector  {u32(data, image.MAIN_OFFSET + 4):#010x}')
    add('')
    add('panel image')
    add(f'  file          {image.PANEL_OFFSET:#x}..{len(data):#x} ({len(data) - image.PANEL_OFFSET:#x} bytes)')
    add(f'  initial SP    {u32(data, image.PANEL_OFFSET):#010x}')
    add(f'  reset vector  {u32(data, image.PANEL_OFFSET + 4):#010x}')
    add(f'  trailer       length {u32(data, len(data) - 8):#x}, version {text(data, len(data) - 4, 4)}')
    add('')
    add(f'loader table at {image.SCATTER_TABLE:#x}, {image.SCATTER_RECORDS} records, end pointer at {image.SCATTER_END_LITERAL:#x}')
    for i, (source, dest, length, helper) in enumerate(image.scatter_records(data)):
        role = image.HELPERS.get(helper, '?')
        origin = f'{source:#010x} -> ' if role != 'zero' else '(source ignored) -> '
        add(f'  [{i:2d}] {role:6s} {origin}{dest:#010x}  {length:#x} bytes')
    add(f'  free slots after the table: {(image.SCATTER_LIMIT - image.SCATTER_TABLE_END) // 16}')
    add('')
    add('audio code')
    add(f'  {image.AUDIO_SOURCE:#x} -> {image.AUDIO_DEST:#x}, {image.AUDIO_LENGTH:#x} bytes, copied by {image.COPY:#x}')
    add(f'  source span {image.AUDIO_SOURCE:#x}..{image.AUDIO_SOURCE + image.AUDIO_LENGTH:#x} is free once the copy has run')
    return '\n'.join(out)


def disassemble(blob, base, address, count):
    from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB, CS_MODE_MCLASS
    offset = address - base
    if offset < 0 or offset >= len(blob):
        raise SystemExit(f'{address:#x} is outside {base:#x}..{base + len(blob):#x}')
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB | CS_MODE_MCLASS)
    lines = [f'{a:08x}  {blob[a - base:a - base + s].hex():<10s} {m:<10s} {op}' for a, s, m, op in md.disasm_lite(blob[offset:offset + count * 4], address)]
    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--code', nargs=2, metavar=('ADDRESS', 'COUNT'), help='disassemble MAIN at a runtime address')
    parser.add_argument('--audio', nargs=2, metavar=('ADDRESS', 'COUNT'), help='disassemble the audio code at its RAM address')
    args = parser.parse_args()
    data = image.load()
    if args.code:
        print(disassemble(image.main_image(data), image.LOAD_BASE, int(args.code[0], 0), int(args.code[1])))
    elif args.audio:
        print(disassemble(image.audio_code(data), image.AUDIO_DEST, int(args.audio[0], 0), int(args.audio[1])))
    else:
        print(layout(data))


if __name__ == '__main__':
    main()
