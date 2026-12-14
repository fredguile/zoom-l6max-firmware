#!/usr/bin/env python3
"""The mode-bytes probe: the Firmware page shows whether two bytes of the saved settings survive.

  python tools/firmware/build_probe.py

What changes in the stock package:

- The routine in src/l6max/probe.S, in the empty slots after the loader's table.
- One more loader record, which copies that routine to 0x800f5000. That
  address is inside the span the audio code's copy leaves free.
- The table's end pointer, which moves by one record.
- The call at 0x80039486, which becomes a branch to the routine.
- The checksum.

Nothing else changes, and the version stays at Zoom's 1.10.

The routine reads the two bytes at CONFIG+0xb1c and CONFIG+0xb1d. If they hold
a5 5a it writes the letter d after the version, because they came back from the
flash. If they do not, it writes a5 5a, asks for a settings save and writes the
letter c. The mixer is then powered off and on, and the Firmware page is read
again. A d means the two bytes are saved and loaded like the rest of the
settings block, so the stereo AUX mode can be kept there.

Writes release/probe/L6max.BIN and release/probe/manifest.json. Both are
ignored by git, and so is Zoom's stock file in Reference/.
"""
import hashlib, json, os, struct, subprocess, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import l6max_image as image
from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
from elftools.elf.elffile import ELFFile

OUT = image.ROOT / 'release/probe'
ELF = image.ROOT / 'src/l6max/probe.elf'
HOOK = 0x80039486             # the Firmware page's call to the formatter
HOOK_BYTES = bytes.fromhex('58f049fe')
RESUME = HOOK + 4
FORMATTER = 0x8009211c        # the formatter that call reaches
SAVE = 0x8000c168             # the settings save request
BYTES = 0x80460aa0            # CONFIG+0xb1c, the first candidate byte
ROUTINE_SOURCE = 0x800e8cb0   # in the empty slots after the loader's table
ROUTINE_DEST = 0x800f5000     # inside the span the audio copy leaves free
RECORD = image.SCATTER_TABLE_END      # the first empty slot
NEW_TABLE_END = RECORD + 16
LENGTH = 76                   # the routine's size, padding and resume word included


def branch(source, target):
    """Thumb-2 B.W from source to target, checked by an independent decode."""
    delta = target - (source + 4)
    if delta % 2 or not -(1 << 24) <= delta < (1 << 24):
        raise SystemExit(f'no branch from {source:#x} to {target:#x}')
    bits = delta & ((1 << 25) - 1)
    s, i1, i2 = (bits >> 24) & 1, (bits >> 23) & 1, (bits >> 22) & 1
    j1, j2 = 1 ^ i1 ^ s, 1 ^ i2 ^ s
    raw = struct.pack('<HH', 0xf000 | s << 10 | ((bits >> 12) & 0x3ff),
                      0x9000 | j1 << 13 | j2 << 11 | ((bits >> 1) & 0x7ff))
    decoded = list(Cs(CS_ARCH_ARM, CS_MODE_THUMB).disasm(raw, source))
    if len(decoded) != 1 or (decoded[0].mnemonic, decoded[0].op_str) != ('b.w', f'#{target:#x}'):
        raise SystemExit(f'the branch to {target:#x} did not decode as written')
    return raw


def compile_routine():
    """Assemble and link src/l6max/probe.S at its place; return the code bytes."""
    env = dict(os.environ)
    env.setdefault('ZIG_LOCAL_CACHE_DIR', str(image.ROOT / '.zig-cache/local'))
    env.setdefault('ZIG_GLOBAL_CACHE_DIR', str(image.ROOT / '.zig-cache/global'))
    subprocess.run([sys.executable, '-m', 'ziglang', 'cc', '-target', 'thumb-freestanding-eabihf',
                    '-mcpu=cortex_m7+fp_armv8d16sp', '-mfpu=fpv5-d16', '-mfloat-abi=hard', '-Os', '-g',
                    '-ffreestanding', '-fno-builtin', '-fno-stack-protector', '-nostdlib', '-Wall', '-Wextra',
                    '-Werror', '-ffunction-sections', '-fdata-sections', '-Wl,-T,src/l6max/probe.ld',
                    '-Wl,-e,mode_probe', '-Wl,--gc-sections', 'src/l6max/probe.S', '-o', str(ELF.relative_to(image.ROOT))],
                   cwd=image.ROOT, env=env, check=True)
    with ELF.open('rb') as f:
        segments = [s for s in ELFFile(f).iter_segments() if s['p_type'] == 'PT_LOAD' and s['p_filesz']]
        if len(segments) != 1 or segments[0]['p_vaddr'] != ROUTINE_DEST:
            raise SystemExit('the routine did not link at its place')
        return segments[0].data()


def check_routine(code):
    """The linked routine decodes as the source says, and fits where it goes."""
    a = ROUTINE_DEST
    expected = [('bl', f'#{FORMATTER:#x}'), ('mov', 'r1, r8'), ('movs', 'r2, #0'), ('ldrb', 'r3, [r1, r2]'),
                ('cbz', f'r3, #{a + 0x10:#x}'), ('adds', 'r2, #1'), ('b', f'#{a + 0x08:#x}'),
                ('movw', f'r0, #{BYTES & 0xffff:#x}'), ('movt', f'r0, #{BYTES >> 16:#x}'), ('ldrb', 'r3, [r0]'),
                ('cmp', 'r3, #0xa5'), ('bne', f'#{a + 0x24:#x}'), ('ldrb', 'r3, [r0, #1]'), ('cmp', 'r3, #0x5a'),
                ('beq', f'#{a + 0x38:#x}'), ('movs', 'r3, #0xa5'), ('strb', 'r3, [r0]'), ('movs', 'r3, #0x5a'),
                ('strb', 'r3, [r0, #1]'), ('push', '{r1, r2}'), ('bl', f'#{SAVE:#x}'), ('pop', '{r1, r2}'),
                ('movs', 'r3, #0x63'), ('b', f'#{a + 0x3a:#x}'), ('movs', 'r3, #0x64'), ('strb', 'r3, [r1, r2]'),
                ('adds', 'r2, #1'), ('movs', 'r3, #0'), ('strb', 'r3, [r1, r2]'), ('ldr.w', 'pc, [pc, #4]')]
    if len(code) != LENGTH or struct.unpack_from('<I', code, 0x48)[0] != RESUME | 1:
        raise SystemExit(f'the routine is not {LENGTH} bytes ending in the resume address')
    decoded = [(i.mnemonic, i.op_str) for i in Cs(CS_ARCH_ARM, CS_MODE_THUMB).disasm(code[:0x46], a)]
    if decoded != expected:
        raise SystemExit(f'the routine did not decode as written: {decoded}')
    if len(code) % 4 or ROUTINE_SOURCE + len(code) > image.SCATTER_LIMIT:
        raise SystemExit('the routine does not fit the empty slots after the loader table')


def build():
    stock = image.load()
    data = bytearray(stock)
    off = image.offset_of
    if bytes(data[off(HOOK):off(HOOK) + 4]) != HOOK_BYTES:
        raise SystemExit('the Firmware page call is not where it was measured; re-check docs/porting.md')
    if image.u32(data, off(image.SCATTER_END_LITERAL)) != image.SCATTER_TABLE_END:
        raise SystemExit("the loader table's end pointer is not the stock one")
    if bytes(data[off(RECORD):off(image.SCATTER_LIMIT)]) != bytes(image.SCATTER_LIMIT - RECORD):
        raise SystemExit('the slots after the loader table are not empty')
    source, dest, length, helper = image.scatter_records(data)[4]
    if (source, dest, length, helper) != (image.AUDIO_SOURCE, image.AUDIO_DEST, image.AUDIO_LENGTH, image.COPY):
        raise SystemExit('the audio copy is not where it was measured')
    code = compile_routine()
    check_routine(code)
    if not (source <= ROUTINE_DEST and ROUTINE_DEST + len(code) <= source + length):
        raise SystemExit('the routine destination is not inside the span the audio copy leaves free')
    data[off(ROUTINE_SOURCE):off(ROUTINE_SOURCE) + len(code)] = code
    data[off(RECORD):off(RECORD) + 16] = struct.pack('<4I', ROUTINE_SOURCE, ROUTINE_DEST, len(code), image.COPY)
    struct.pack_into('<I', data, off(image.SCATTER_END_LITERAL), NEW_TABLE_END)
    data[off(HOOK):off(HOOK) + 4] = branch(HOOK, ROUTINE_DEST)
    struct.pack_into('>I', data, image.CHECKSUM_OFFSET, image.checksum(data))

    allowed = set()
    for start, size in ((image.CHECKSUM_OFFSET, 4), (off(ROUTINE_SOURCE), len(code)), (off(RECORD), 16),
                        (off(image.SCATTER_END_LITERAL), 4), (off(HOOK), 4)):
        allowed |= set(range(start, start + size))
    changed = [i for i in range(len(data)) if data[i] != stock[i]]
    if len(data) != len(stock) or not set(changed) <= allowed:
        raise SystemExit('a byte changed outside the planned spans')
    for trailer in (image.MAIN_TRAILER, len(stock) - 8):
        if bytes(data[trailer:trailer + 8]) != bytes(stock[trailer:trailer + 8]):
            raise SystemExit('the version changed')
    return stock, bytes(data), changed, code


def main():
    stock, data, changed, code = build()
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / 'L6max.BIN').write_bytes(data)
    spans = [('checksum', image.CHECKSUM_OFFSET, 4), ('routine', image.offset_of(ROUTINE_SOURCE), len(code)),
             ('loader record', image.offset_of(RECORD), 16),
             ('table end pointer', image.offset_of(image.SCATTER_END_LITERAL), 4), ('hook', image.offset_of(HOOK), 4)]
    manifest = dict(
        what="stock L6max v1.10 with one added routine: the Firmware page shows the letter d when the two bytes at "
             f"{BYTES:#x} and {BYTES + 1:#x} hold a5 5a, and writes them, asks for a settings save and shows the "
             "letter c when they do not",
        stock_sha256=hashlib.sha256(stock).hexdigest(),
        image_sha256=hashlib.sha256(data).hexdigest(),
        bytes=len(data),
        routine=dict(source=f'{ROUTINE_SOURCE:#x}', destination=f'{ROUTINE_DEST:#x}', bytes=len(code), hex=code.hex()),
        hook=dict(site=f'{HOOK:#x}', resume=f'{RESUME:#x}'),
        loader_record=dict(table_end=f'{image.SCATTER_TABLE_END:#x}', new_table_end=f'{NEW_TABLE_END:#x}'),
        changed_spans=[dict(what=what, offset=f'{start:#x}', bytes=size) for what, start, size in spans],
        changed_bytes=len(changed),
        restore='copy the stock L6max.bin to the card as L6max.BIN and update with PLAY/STOP held at power-on')
    (OUT / 'manifest.json').write_text(json.dumps(manifest, indent=1) + '\n')
    print(f'wrote {(OUT / "L6max.BIN").relative_to(image.ROOT)}  sha256 {manifest["image_sha256"]}')
    for row in manifest['changed_spans']:
        print(f'  {row["what"]:18s} {row["offset"]}  {row["bytes"]} bytes')
    print(f'  {len(changed)} bytes differ from stock')


if __name__ == '__main__':
    main()
