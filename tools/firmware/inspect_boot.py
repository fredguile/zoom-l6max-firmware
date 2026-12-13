#!/usr/bin/env python3
"""Print what the L6max bootloader in a flash dump looks like. Read-only; it writes nothing.

  python tools/firmware/inspect_boot.py                        the layout
  python tools/firmware/inspect_boot.py --code 0x81d8fd18 40   disassemble the bootloader at an address
  python tools/firmware/inspect_boot.py --first 0x2020e015 40  disassemble the first stage at an address

The dump is Reference/FLASH.BIN by default. docs/bootloader.md says what the
addresses mean.
"""
import argparse, hashlib, struct, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import scatter_codec

ROOT = Path(__file__).resolve().parents[2]
DUMP = ROOT / 'Reference/FLASH.BIN'
BOOT_END = 0x50000          # the bootloader occupies the first 0x50000 bytes of the flash
FIRST_END = 0x9100          # the first stage's bytes end here
FIRST_BASE = 0x2020bc00     # where the first stage runs
BOOT_FLASH = 0x10000        # the bootloader's first byte in flash
BOOT_BASE = 0x81d8f000      # where the bootloader runs
SCATTER = 0x81dc65cc        # the bootloader's start-up records
PORT_TABLE = 0x81dc4e84     # GPIO bases, indexed by the port number the pin readers pass
PIN_READER = 0x81d95468
KEY_READERS = ((0x81d95530, 'key word bit 0'), (0x81d95528, 'key word bit 1'),
               (0x81d95548, 'key word bit 2'), (0x81d95550, 'key word bit 3'))
STATES = (('boot', 0x81e89024), ('initial', 0x81e8903c), ('update', 0x81e89054))
STRINGS = ((0x81dc4d9c, "the marker's first bytes"), (0x81dc4da1, 'the marker at 0x1f7fc8'),
           (0x81dc4eb0, 'the system component header'), (0x81dc4ec0, 'the bootloader component header'))
UPDATE = (('check the component', 0x81d900e8), ('erase', 0x81d900a8), ('write', 0x81d8ffb8),
          ('verify, then write the last piece', 0x81d90278), ('erase primitive', 0x81d908d0),
          ('program primitive', 0x81d90e18), ('read primitive', 0x81d90d48),
          ('start MAIN', 0x81d8fd18), ('check the marker', 0x81daebd8), ('the boot decision', 0x81d94100),
          ('the boot reason', 0x81d94130))


def off(address):
    """The flash offset of a bootloader address."""
    return address - BOOT_BASE + BOOT_FLASH


def u32(data, offset):
    return struct.unpack_from('<I', data, offset)[0]


def text(data, offset, length):
    return data[offset:offset + length].split(b'\x00')[0].decode('ascii', 'replace').rstrip()


def pin(data, address):
    """The port number and the pin that a key reader passes to the pin reader."""
    from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB, CS_MODE_MCLASS
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB | CS_MODE_MCLASS)
    port = number = None
    for _, _, mnemonic, operands in md.disasm_lite(data[off(address):off(address) + 16], address):
        if mnemonic == 'movs' and operands.startswith('r0, #'):
            port = int(operands.split('#')[1], 0)
        elif mnemonic == 'movs' and operands.startswith('r1, #'):
            number = int(operands.split('#')[1], 0)
        elif mnemonic in ('b.w', 'bl', 'bx'):
            break
    return port, number


def calls_outside(data, length):
    """How many direct calls in the bootloader go to an address outside it."""
    from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB, CS_MODE_MCLASS
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB | CS_MODE_MCLASS)
    md.skipdata = True
    outside = 0
    for _, _, mnemonic, operands in md.disasm_lite(data[BOOT_FLASH:BOOT_FLASH + length], BOOT_BASE):
        if mnemonic in ('bl', 'b.w') and operands.startswith('#0x'):
            if not BOOT_BASE <= int(operands[1:], 16) < BOOT_BASE + length:
                outside += 1
    return outside


def layout(data):
    out = []
    add = out.append
    length = u32(data, 0x4fff8)
    add(f'file            {DUMP.relative_to(ROOT)}')
    add(f'size            {len(data):#x} bytes ({len(data)})')
    add(f'sha256          {hashlib.sha256(data).hexdigest()}')
    add('')
    add('first stage')
    add(f'  flash         0x0..{FIRST_END:#x}')
    add(f'  runs at       {FIRST_BASE:#x}')
    add(f'  header at     0x1000: tag {u32(data, 0x1000):#010x}, entry {u32(data, 0x1004):#010x}, '
        f'load address {u32(data, 0x1020):#010x}')
    add(f'  copyright     {text(data, 0x8f87, 0x30)}')
    add('')
    add('bootloader')
    add(f'  flash         {BOOT_FLASH:#x}..{BOOT_FLASH + length:#x} ({length:#x} bytes)')
    add(f'  runs at       {BOOT_BASE:#x}')
    add(f'  initial SP    {u32(data, BOOT_FLASH):#010x}')
    add(f'  reset vector  {u32(data, BOOT_FLASH + 4):#010x}')
    add(f'  trailer       {text(data, 0x4ffc0, 0x30)}')
    add(f'  length        {length:#x} at 0x4fff8, version {text(data, 0x4fffc, 4)} at 0x4fffc')
    add(f'  direct calls outside {BOOT_BASE:#x}..{BOOT_BASE + length:#x}: {calls_outside(data, length)}')
    add('')
    add(f'start-up records at {SCATTER:#x}')
    for i in range(3):
        source, dest, size, helper = struct.unpack_from('<4I', data, off(SCATTER + 16 * i))
        add(f'  [{i}] {source:#010x} -> {dest:#010x}  {size:#x} bytes  by {helper:#x}')
    source, dest, size, _ = struct.unpack_from('<4I', data, off(SCATTER))
    start = data[off(source):off(source) + 0x400]
    loaded, _ = scatter_codec.expand(start, size)
    add('')
    add('states, from the first record')
    for name, address in STATES:
        entry, leave, run = struct.unpack_from('<3I', loaded, address - dest + 12)
        add(f'  {name:8s} {address:#x}  entry {entry & ~1:#x}  exit {leave & ~1:#x}  run {run & ~1:#x}')
    add('')
    add(f'keys, read by {PIN_READER:#x} through the port table at {PORT_TABLE:#x}')
    ports = [u32(data, off(PORT_TABLE + 4 * i)) for i in range(6)]
    for address, what in KEY_READERS:
        port, number = pin(data, address)
        add(f'  {what}  {address:#x}  port {port} ({ports[port]:#x}) pin {number} (GPIO{port}_IO{number:02d})')
    add('')
    add('strings the update uses')
    for address, what in STRINGS:
        raw = data[off(address):off(address) + 0x40].split(b'\x00')[0]
        add(f'  {address:#x}  {raw!r}  {what}')
    add('')
    add('where the update code is')
    for what, address in UPDATE:
        add(f'  {address:#x}  {what}')
    return '\n'.join(out)


def disassemble(blob, base, address, count):
    from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB, CS_MODE_MCLASS
    address &= ~1                      # a code address with the Thumb bit is still an even offset
    offset = address - base
    if offset < 0 or offset >= len(blob):
        raise SystemExit(f'{address:#x} is outside {base:#x}..{base + len(blob):#x}')
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB | CS_MODE_MCLASS)
    lines = [f'{a:08x}  {blob[a - base:a - base + s].hex():<10s} {m:<10s} {op}' for a, s, m, op in md.disasm_lite(blob[offset:offset + count * 4], address)]
    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--dump', default=str(DUMP), help='the flash dump to read')
    parser.add_argument('--code', nargs=2, metavar=('ADDRESS', 'COUNT'), help='disassemble the bootloader at an address')
    parser.add_argument('--first', nargs=2, metavar=('ADDRESS', 'COUNT'), help='disassemble the first stage at an address')
    args = parser.parse_args()
    path = Path(args.dump)
    if not path.exists():
        raise SystemExit(f'{path}: no flash dump. Take one with the backup image, see README.md.')
    data = path.read_bytes()
    if len(data) != 0x200000:
        raise SystemExit(f'{path}: {len(data)} bytes, which is not a 2 MB flash dump')
    if args.code:
        print(disassemble(data[BOOT_FLASH:BOOT_FLASH + u32(data, 0x4fff8)], BOOT_BASE, int(args.code[0], 0), int(args.code[1])))
    elif args.first:
        print(disassemble(data[:FIRST_END], FIRST_BASE, int(args.first[0], 0), int(args.first[1])))
    else:
        print(layout(data))


if __name__ == '__main__':
    main()
