#!/usr/bin/env python3
"""The release image: the stereo AUX send, its AUX 1 hold and the linked AUX limiters.

  python tools/firmware/build_l6max.py

What changes in the stock package:

- Ten sites in MAIN become a branch or a call into the added code.
- The two AUX limiter detectors of the audio code call the added code's
  routines, and the audio code is stored packed. The stock decoder expands it
  to 0x20220000 at start-up, so the mixer runs the audio code with those two
  call sites changed and nothing else.
- That leaves most of the span the audio copy read from free. Two more loader
  records go in the empty slots after the table. The first expands the added
  code to its place in that span, and the second zeroes the added code's
  globals.
- The table's end pointer moves by two records.
- The checksum.

The added code is src/l6max/hooks.S, src/l6max/stereo_aux.c and
src/l6max/panel.c. Nothing else changes, the version stays at Zoom's 1.10,
and the Firmware page shows 1.10c.

Writes release/l6max/L6max.BIN and release/l6max/manifest.json. Both are
ignored by git, and so is Zoom's stock file in Reference/.
"""
import hashlib, json, os, struct, subprocess, sys, tempfile
from collections import namedtuple
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import l6max_image as image
import scatter_codec
from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB, CS_MODE_MCLASS
from elftools.elf.elffile import ELFFile

OUT = image.ROOT / 'release/l6max'
ELF = image.ROOT / 'src/l6max/l6max.elf'
SOURCES = ['src/l6max/hooks.S', 'src/l6max/stereo_aux.c', 'src/l6max/panel.c']

# The stock functions the added code calls, with the Thumb bit. The build
# refuses added code that calls anything else, or that leaves one of these out.
CALLS = {0x8009211d: 'the Firmware page formatter',
         0x80027b31: "Main's event receive",
         0x80028089: "Main's event post",
         0x8005fec1: 'the coefficient updater',
         0x80012059: 'the mono pan setter',
         0x80011081: 'the stereo balance setter',
         0x80010bf1: 'the bulk recompute',
         0x8000c451: 'the select LED setter',
         0x80091361: 'the task create',
         0x8008e771: 'the task delay'}
# The stock addresses the added code leaves through, with the Thumb bit.
JUMPS = {0x8003948b: 'the Firmware page after its formatter call',
         0x80014005: 'the gain-ramp request after its prologue',
         0x80053c35: 'the view drawing after its prologue',
         0x80036a45: "Main's key handler after its prologue"}
SYMBOLS = ('label_hook', 'sa_ramp_original', 'view_draw_original', 'key_original', 'sa_limit_a', 'sa_limit_b',
           'sa_ramp', 'sa_mono_pan', 'sa_balance', 'sa_reset', 'startup_register', 'main_receive', 'key_hook',
           'panel_draw', 'aux_mode', 'sa_louder')
# The diagnostic image has these three and the release image does not.
DIAG_SYMBOLS = ('diag_hook', 'diag_aux1', 'diag_press')

# MAIN. kind branch: the site becomes a branch to the symbol, padded with a nop
# when the site is longer than four bytes. kind call: the site is a call and
# becomes a call of the symbol.
MAIN_SITES = (
    dict(name='sa_ramp', site=0x80014000, original='10b584b0', kind='branch', symbol='sa_ramp',
         decode=['push {r4, lr}', 'sub sp, #0x10'],
         what='the gain-ramp request: an AUX 1 request becomes a request for each side of the pair'),
    dict(name='sa_mono_pan', site=0x80004380, original='01230df069be', kind='branch', symbol='sa_mono_pan',
         decode=['movs r3, #1', 'b.w #0x80012058'],
         what='the mono pan veneer: in stereo the pair is refreshed with the new pan'),
    dict(name='sa_balance', site=0x800040d8, original='032888bf', kind='branch', symbol='sa_balance',
         decode=['cmp r0, #3', 'it hi'],
         what='the stereo balance veneer: in stereo the pair is refreshed with the new balance'),
    dict(name='sa_reset1', site=0x8002fbd8, original='d4f7e2f9', kind='call', symbol='sa_reset',
         decode=['bl #0x80003fa0'],
         what='the end of the reset of all channels: in stereo every gain goes through the filter again'),
    dict(name='sa_reset2', site=0x80004abe, original='0cf097f8', kind='call', symbol='sa_reset',
         decode=['bl #0x80010bf0'],
         what='the end of the reset of one channel pair: in stereo every gain goes through the filter again'),
    dict(name='startup_idle', site=0x8008ecb8, original='4ff02000', kind='call', symbol='startup_register',
         decode=['mov.w r0, #0x20'],
         what='after the idle task exists: the task that polls the hold is created'),
    dict(name='receive', site=0x8003633e, original='f1f7f7fb', kind='call', symbol='main_receive',
         decode=['bl #0x80027b30'],
         what="Main's one event receive call: the hold's event toggles the mode"),
    dict(name='view_draw', site=0x80053c30, original='70b50446', kind='branch', symbol='panel_draw',
         decode=['push {r4, r5, r6, lr}', 'mov r4, r0'],
         what='the view drawing: in stereo the AUX 2 view is drawn as AUX 1 and both AUX lights are lit after it'),
    dict(name='key', site=0x80036a40, original='2de9f047', kind='branch', symbol='key_hook',
         decode=['push.w {r4, r5, r6, r7, r8, sb, sl, lr}'],
         what="Main's key handler: it notes when AUX 1 goes down and when it comes up, which times the hold"),
    dict(name='label', site=0x80039486, original='58f049fe', kind='branch', symbol='label_hook',
         decode=['bl #0x8009211c'],
         what='the Firmware page shows the version with the letter c'),
)
# The audio code, at its address in RAM. Each site becomes movw/movt r0 with
# the routine's address, blx r0 and a nop.
AUDIO_SITES = (
    dict(name='limiter_aux1', site=0x2022bd4a, original='95ed000a04f020fbb4ee480a', symbol='sa_limit_a',
         decode=['vldr s0, [r5]', 'bl #0x20230392', 'vcmp.f32 s0, s16'],
         what="AUX 1's limiter detector: in stereo it reads the louder of the two sides"),
    dict(name='limiter_aux2', site=0x2022bfce, original='95ed000a04f0def9b4ee480a', symbol='sa_limit_b',
         decode=['vldr s0, [r5]', 'bl #0x20230392', 'vcmp.f32 s0, s16'],
         what="AUX 2's limiter detector: in stereo it reads the louder values AUX 1's kept"),
)

# Where everything goes in the span the audio copy leaves free. The added
# code's address is fixed, so it does not depend on how well the audio code
# packs. The packed audio code takes 0xa676 bytes, and the room before the
# added code is 0xa6b8.
CODE_START = 0x800ff100
CODE_ROOM = 0x1000
GLOBALS_ROOM = 0x400
RECORD_CODE = image.SCATTER_TABLE_END      # the first empty slot
RECORD_GLOBALS = RECORD_CODE + 16          # the second
NEW_TABLE_END = RECORD_GLOBALS + 16
CODE_SCAN = (image.LOAD_BASE + 0x400, image.SCATTER_TABLE)   # MAIN's code, for the branch scan

Layout = namedtuple('Layout', 'audio packed_audio code globals_start globals_size packed_code_start packed_code '
                              'names main_patches audio_patches')

SCRIPT = """/* Generated by tools/firmware/build_l6max.py for this build. */
ENTRY(label_hook)
PHDRS {{ code PT_LOAD FLAGS(5); globals PT_LOAD FLAGS(6); }}
MEMORY {{
  added_code (rx) : ORIGIN = {code_start:#x}, LENGTH = {code_room:#x}
  added_globals (rw) : ORIGIN = {globals_origin:#x}, LENGTH = {globals_room:#x}
}}
SECTIONS {{
  . = {code_start:#x};
  .text : {{ *(.text.label_hook) *(.text*) *(.rodata*) }} > added_code :code
  . = {globals_origin:#x};
  .globals (NOLOAD) : {{ *(.bss*) *(.data*) *(COMMON) }} > added_globals :globals
  /DISCARD/ : {{ *(.ARM.exidx*) *(.comment*) *(.note*) }}
}}
"""


def align4(value):
    return (value + 3) & ~3


def disasm(raw, address):
    return list(Cs(CS_ARCH_ARM, CS_MODE_THUMB | CS_MODE_MCLASS).disasm(raw, address))


def text(raw, address):
    return [f'{i.mnemonic} {i.op_str}'.strip() for i in disasm(raw, address)]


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
    decoded = disasm(raw, source)
    if len(decoded) != 1 or (decoded[0].mnemonic, decoded[0].op_str) != ('b.w', f'#{target:#x}'):
        raise SystemExit(f'the branch to {target:#x} did not decode as written')
    return raw


def call(source, target):
    """Thumb-2 BL from source to target, checked by an independent decode."""
    first, second = struct.unpack('<2H', branch(source, target))
    raw = struct.pack('<2H', first, second | 0x4000)     # BL is B.W with this bit set
    decoded = disasm(raw, source)
    if len(decoded) != 1 or (decoded[0].mnemonic, decoded[0].op_str) != ('bl', f'#{target:#x}'):
        raise SystemExit(f'the call to {target:#x} did not decode as written')
    return raw


def mov16(imm16, top=False, rd=0):
    """MOVW (or MOVT) rd,#imm16, encoding T3."""
    i, imm4, imm3, imm8 = (imm16 >> 11) & 1, imm16 >> 12, (imm16 >> 8) & 7, imm16 & 255
    return struct.pack('<2H', (0xf2c0 if top else 0xf240) | i << 10 | imm4, imm3 << 12 | rd << 8 | imm8)


def main_patch(stock, spec, target):
    """The bytes for one MAIN site, checked against the stock image and an independent decode."""
    site, old = spec['site'], bytes.fromhex(spec['original'])
    if stock[image.offset_of(site):image.offset_of(site) + len(old)] != old:
        raise SystemExit(f"{spec['name']}: the stock bytes at {site:#x} are not the ones this build expects")
    decoded = disasm(old, site)
    if text(old, site) != spec['decode'] or sum(i.size for i in decoded) != len(old):
        raise SystemExit(f"{spec['name']}: the site at {site:#x} does not decode as this build expects")
    patch = (branch(site, target & ~1) + b'\x00\xbf' * ((len(old) - 4) // 2) if spec['kind'] == 'branch'
             else call(site, target & ~1))
    if len(patch) != len(old):
        raise SystemExit(f"{spec['name']}: the patch is not the length of the site")
    return patch


def audio_patch(audio, spec, target, code_start):
    """The bytes for one site of the audio code, checked the same way."""
    site, old = spec['site'], bytes.fromhex(spec['original'])
    offset = site - image.AUDIO_DEST
    if audio[offset:offset + len(old)] != old:
        raise SystemExit(f"{spec['name']}: the audio code at {site:#x} is not the one this build expects")
    if text(old, site) != spec['decode']:
        raise SystemExit(f"{spec['name']}: the site at {site:#x} does not decode as this build expects")
    if not target & 1 or not code_start <= target & ~1 < code_start + CODE_ROOM:
        raise SystemExit(f"{spec['name']}: the routine must be Thumb code in the added code")
    patch = mov16(target & 0xffff) + mov16(target >> 16, top=True) + b'\x80\x47' + b'\x00\xbf'
    if len(patch) != len(old) or text(patch, site) != [f'movw r0, #{target & 0xffff:#x}', f'movt r0, #{target >> 16:#x}',
                                                       'blx r0', 'nop']:
        raise SystemExit(f"{spec['name']}: the patch did not decode as written")
    return patch


def compile_code(code_start, diagnostic=False):
    """Assemble and link the added code at its place; return its bytes, its globals and its symbols."""
    globals_origin = code_start + CODE_ROOM
    env = dict(os.environ)
    env.setdefault('ZIG_LOCAL_CACHE_DIR', str(image.ROOT / '.zig-cache/local'))
    env.setdefault('ZIG_GLOBAL_CACHE_DIR', str(image.ROOT / '.zig-cache/global'))
    with tempfile.TemporaryDirectory() as folder:
        script = Path(folder) / 'l6max.ld'
        script.write_text(SCRIPT.format(code_start=code_start, code_room=CODE_ROOM,
                                        globals_origin=globals_origin, globals_room=GLOBALS_ROOM))
        subprocess.run([sys.executable, '-m', 'ziglang', 'cc', '-target', 'thumb-freestanding-eabihf',
                        '-mcpu=cortex_m7+fp_armv8d16sp', '-mfpu=fpv5-d16', '-mfloat-abi=hard', '-Os', '-g',
                        '-ffreestanding', '-fno-builtin', '-fno-stack-protector', '-nostdlib', '-Wall', '-Wextra',
                        '-Werror', '-ffunction-sections', '-fdata-sections', f'-Wl,-T,{script}',
                        '-Wl,-e,label_hook', '-Wl,--gc-sections', *(['-DL6MAX_DIAG'] if diagnostic else []),
                        *SOURCES, '-o', str(ELF.relative_to(image.ROOT))],
                       cwd=image.ROOT, env=env, check=True)
    with ELF.open('rb') as f:
        elf = ELFFile(f)
        loaded = [s for s in elf.iter_segments() if s['p_type'] == 'PT_LOAD' and s['p_filesz']]
        globals_section = elf.get_section_by_name('.globals')
        symbols = elf.get_section_by_name('.symtab')
        if len(loaded) != 1 or loaded[0]['p_vaddr'] != code_start:
            raise SystemExit('the added code did not link at its place')
        if globals_section is None:
            raise SystemExit('the linker script did not place the globals')
        code = loaded[0].data()
        globals_start, globals_size = globals_section['sh_addr'], globals_section['sh_size']
        names = {s.name: s['st_value'] for s in symbols.iter_symbols() if s.name}
        sizes = {s.name: s['st_size'] for s in symbols.iter_symbols() if s.name}
        entry = elf.header['e_entry']
    missing = [name for name in SYMBOLS if name not in names]
    missing += [name for name in DIAG_SYMBOLS if diagnostic and name not in names]
    if missing:
        raise SystemExit(f'the added code has no {", ".join(missing)}')
    if entry & ~1 != code_start or names['label_hook'] & ~1 != code_start:
        raise SystemExit('the hook is not the first thing in the added code')
    if not code or len(code) > CODE_ROOM:
        raise SystemExit('the added code does not fit the room the linker leaves for it')
    if not globals_size or globals_size % 4 or globals_size > GLOBALS_ROOM:
        raise SystemExit('the globals do not fit their room, or their length is not a multiple of four')
    if globals_start != globals_origin:
        raise SystemExit('the globals are not where the linker script puts them')
    for name, size in (('aux_mode', 4), ('sa_louder', 256)):
        at = names[name]
        if sizes[name] != size or not globals_start <= at <= globals_start + globals_size - size \
                or (name == 'sa_louder' and at % 4):
            raise SystemExit(f'{name} is not inside the globals, or is not where it belongs')
    return code, globals_start, globals_size, names


def routine(code, a, start, expected, target):
    """A routine of the added code decodes as written and leaves through `target`."""
    body = []
    for i in disasm(code[start - a:], start):
        if i.mnemonic == 'ldr.w' and i.op_str.startswith('pc, [pc, #'):
            literal = ((i.address + 4) & ~3) + int(i.op_str.split('#')[1][:-1], 0)
            if literal + 4 > a + len(code):
                raise SystemExit('a routine leaves through a word outside the added code')
            if [(x.mnemonic, x.op_str) for x in body] != expected or struct.unpack_from('<I', code, literal - a)[0] != target:
                raise SystemExit(f'the routine at {start:#x} did not assemble as written')
            return
        body.append(i)
    raise SystemExit(f'the routine at {start:#x} does not end by leaving through an address')


def limiter(code, a, start, mode, louder, second):
    """A limiter routine decodes as written: its own side, the mode test, then `second`."""
    found = disasm(code[start - a:start - a + 26 + 4 * len(second)], start)
    head = [('vldr', 's0, [r5]'), ('vabs.f32', 's0, s0'), ('movw', f'r0, #{mode & 0xffff:#x}'),
            ('movt', f'r0, #{mode >> 16:#x}'), ('ldr', 'r0, [r0]')]
    if [(i.mnemonic, i.op_str) for i in found[:5]] != head or len(found) != 8 + len(second):
        raise SystemExit(f'the limiter routine at {start:#x} did not assemble as written')
    if (found[5].mnemonic, found[5].op_str) != ('cbz', f'r0, #{found[5].address + 2 + 4 * len(second):#x}'):
        raise SystemExit(f'the limiter routine at {start:#x} does not skip its stereo part as written')
    if [(i.mnemonic, i.op_str) for i in found[6:]] != second + [('vcmp.f32', 's0, s16'), ('bx', 'lr')]:
        raise SystemExit(f'the limiter routine at {start:#x} did not assemble as written')


def check_code(code, a, names):
    """The linked code is the source as written, and it calls only the stock functions it is meant to."""
    routine(code, a, names['label_hook'] & ~1,
            [('movw', 'r3, #0x211d'), ('movt', 'r3, #0x8009'), ('blx', 'r3'), ('mov', 'r1, r8'),
             ('movs', 'r2, #0'), ('ldrb', 'r3, [r1, r2]'), ('cbz', f'r3, #{a + 0x16:#x}'), ('adds', 'r2, #1'),
             ('b', f'#{a + 0x0e:#x}'), ('movs', 'r3, #0x63'), ('strb', 'r3, [r1, r2]'), ('adds', 'r2, #1'),
             ('movs', 'r3, #0'), ('strb', 'r3, [r1, r2]')], 0x8003948b)
    routine(code, a, names['sa_ramp_original'] & ~1, [('push', '{r4, lr}'), ('sub', 'sp, #0x10')], 0x80014005)
    routine(code, a, names['view_draw_original'] & ~1, [('push', '{r4, r5, r6, lr}'), ('mov', 'r4, r0')], 0x80053c35)
    routine(code, a, names['key_original'] & ~1, [('push.w', '{r4, r5, r6, r7, r8, sb, sl, lr}')], 0x80036a45)
    mode, louder = names['aux_mode'], names['sa_louder']
    limiter(code, a, names['sa_limit_a'] & ~1, mode, louder,
            [('vldr', 's2, [r5, #0x100]'), ('vabs.f32', 's2, s2'), ('vmaxnm.f32', 's0, s0, s2'),
             ('movw', f'r0, #{louder & 0xffff:#x}'), ('movt', f'r0, #{louder >> 16:#x}'),
             ('add.w', 'r0, r0, r7, lsl #2'), ('vstr', 's0, [r0]')])
    limiter(code, a, names['sa_limit_b'] & ~1, mode, louder,
            [('movw', f'r0, #{louder & 0xffff:#x}'), ('movt', f'r0, #{louder >> 16:#x}'),
             ('add.w', 'r0, r0, r7, lsl #2'), ('vldr', 's0, [r0]')])

    # Follow the addresses the code builds in registers, so that a call whose
    # address is computed from another one is still known.
    registers, called = {}, set()
    general = {f'r{n}' for n in range(13)} | {'sl', 'fp', 'sb', 'ip', 'lr'}
    for i in disasm(code, a):
        if i.mnemonic in ('bl', 'b.w', 'b') and i.op_str.startswith('#'):
            target = int(i.op_str[1:], 0)
            if not a <= target < a + len(code):
                if target | 1 not in CALLS:
                    raise SystemExit(f'the added code branches to {target:#x} at {i.address:#x}, which is not a stock function it is meant to call')
                called.add(target | 1)
            continue
        if i.mnemonic in ('blx', 'bx') and i.op_str.strip() != 'lr':
            target = registers.get(i.op_str.strip())
            if not isinstance(target, int) or not (a <= (target & ~1) < a + len(code) or target in CALLS):
                raise SystemExit(f'the added code calls {i.op_str} at {i.address:#x}, which is not an address it builds')
            if target in CALLS:
                called.add(target)
            continue
        register, _, operand = i.op_str.partition(',')
        operand = operand.strip()
        source = operand.split(',')[0].strip()
        known = isinstance(registers.get(source), int)
        if i.mnemonic == 'movw':
            registers[register] = int(operand.lstrip('#'), 0)
        elif i.mnemonic == 'movt':
            registers[register] = (registers.get(register, 0) & 0xffff) | int(operand.lstrip('#'), 0) << 16
        elif i.mnemonic == 'mov' and known:
            registers[register] = registers[source]
        elif i.mnemonic in ('add', 'add.w', 'addw', 'sub', 'sub.w', 'subw') and known and '#' in operand \
                and operand.count(',') == 1:
            amount = int(operand.split('#')[1], 0)
            registers[register] = registers[source] + (amount if i.mnemonic.startswith('add') else -amount)
        elif i.mnemonic in ('ldr', 'ldr.w') and operand.startswith('[pc, #'):
            literal = ((i.address + 4) & ~3) + int(operand[6:-1], 0)
            value = struct.unpack_from('<I', code, literal - a)[0] if 0 <= literal - a <= len(code) - 4 else None
            if register == 'pc' and value not in JUMPS:
                raise SystemExit(f'the added code leaves through {value:#x} at {i.address:#x}, which is not a stock address it is meant to leave through')
            registers[register] = value
        elif register in general:
            registers[register] = None
    if called != set(CALLS):
        named = sorted(CALLS.get(address, f'{address:#x}') for address in called)
        raise SystemExit(f'the added code calls {named}, which is not the stock functions it is meant to call')


def interior_branches(stock, patches):
    """Direct branches in MAIN whose target is inside a span a patch displaces."""
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB | CS_MODE_MCLASS)
    md.skipdata = True
    lo, hi = CODE_SCAN
    found = []
    for address, _, mnemonic, ops in md.disasm_lite(stock[image.offset_of(lo):image.offset_of(hi)], lo):
        if not (mnemonic.startswith('b') or mnemonic in ('cbz', 'cbnz')):
            continue
        try:
            target = int(ops.rsplit('#', 1)[1], 0)
        except (IndexError, ValueError):
            continue
        if any(site < target < site + len(patch) for site, patch in patches):
            found.append(f'{mnemonic} {ops} at {address:#x} enters the span at {target:#x}')
    return found


def plan(stock, diagnostic=False):
    """Everything the image holds in the span the audio copy leaves free, and every patch."""
    code_start = CODE_START
    code, globals_start, globals_size, names = compile_code(code_start, diagnostic)
    audio = bytearray(image.audio_code(stock))
    audio_patches = []
    for spec in AUDIO_SITES:
        patch = audio_patch(audio, spec, names[spec['symbol']] | 1, code_start)
        audio[spec['site'] - image.AUDIO_DEST:spec['site'] - image.AUDIO_DEST + len(patch)] = patch
        audio_patches.append(dict(name=spec['name'], site=spec['site'], symbol=spec['symbol'], what=spec['what'],
                                  original=spec['original'], patch=patch.hex(), target=names[spec['symbol']] | 1))
    audio = bytes(audio)
    packed_audio = scatter_codec.compress(audio)
    if scatter_codec.expand(packed_audio, len(audio)) != (audio, len(packed_audio)):
        raise SystemExit('the packed audio code does not expand back to the audio code')
    if image.AUDIO_SOURCE + len(packed_audio) > code_start:
        raise SystemExit('the packed audio code runs into the place of the added code')
    packed_code = scatter_codec.compress(code)
    if scatter_codec.expand(packed_code, len(code)) != (code, len(packed_code)):
        raise SystemExit('the packed added code does not expand back to the added code')
    packed_code_start = align4(globals_start + globals_size)
    if packed_code_start + len(packed_code) > image.AUDIO_SOURCE + image.AUDIO_LENGTH:
        raise SystemExit('the packed added code does not fit the span the audio copy leaves free')
    if not code_start + len(code) <= globals_start <= packed_code_start:
        raise SystemExit('the added code, its globals and its packed form overlap')
    main_patches = [dict(name=spec['name'], site=spec['site'], symbol=spec['symbol'], kind=spec['kind'], what=spec['what'],
                         original=spec['original'], patch=main_patch(stock, spec, names[spec['symbol']]).hex(),
                         target=names[spec['symbol']] | 1) for spec in MAIN_SITES]
    check_code(code, code_start, names)
    inside = interior_branches(stock, [(p['site'], bytes.fromhex(p['patch'])) for p in main_patches])
    if inside:
        raise SystemExit('a direct branch enters a displaced span: ' + '; '.join(inside))
    return Layout(audio, packed_audio, code, globals_start, globals_size, packed_code_start, packed_code, names,
                  main_patches, audio_patches)


def build(diagnostic=False):
    stock = image.load()
    data = bytearray(stock)
    off = image.offset_of
    if image.u32(data, off(image.SCATTER_END_LITERAL)) != image.SCATTER_TABLE_END:
        raise SystemExit("the loader table's end pointer is not the stock one")
    if bytes(data[off(RECORD_CODE):off(image.SCATTER_LIMIT)]) != bytes(image.SCATTER_LIMIT - RECORD_CODE):
        raise SystemExit('the slots after the loader table are not empty')
    if image.scatter_records(data)[4] != (image.AUDIO_SOURCE, image.AUDIO_DEST, image.AUDIO_LENGTH, image.COPY):
        raise SystemExit('the audio copy is not where it was measured')
    for index, (source, _, _, helper) in enumerate(image.scatter_records(data)):
        if index != 4 and helper != image.ZERO and image.AUDIO_SOURCE <= source < image.AUDIO_SOURCE + image.AUDIO_LENGTH:
            raise SystemExit(f'loader record {index} reads from the span the added code takes')
    layout = plan(stock, diagnostic)
    code_start = CODE_START

    span = bytearray(b'\xff') * image.AUDIO_LENGTH
    span[:len(layout.packed_audio)] = layout.packed_audio
    at = layout.packed_code_start - image.AUDIO_SOURCE
    span[at:at + len(layout.packed_code)] = layout.packed_code
    data[off(image.AUDIO_SOURCE):off(image.AUDIO_SOURCE) + image.AUDIO_LENGTH] = span
    struct.pack_into('<I', data, off(image.SCATTER_TABLE + 16 * 4) + 12, image.DECODE)   # the audio record's helper
    data[off(RECORD_CODE):off(RECORD_CODE) + 16] = struct.pack(
        '<4I', layout.packed_code_start, code_start, len(layout.code), image.DECODE)
    data[off(RECORD_GLOBALS):off(RECORD_GLOBALS) + 16] = struct.pack(
        '<4I', 0, layout.globals_start, layout.globals_size, image.ZERO)
    struct.pack_into('<I', data, off(image.SCATTER_END_LITERAL), NEW_TABLE_END)
    for patch in layout.main_patches:
        raw = bytes.fromhex(patch['patch'])
        data[off(patch['site']):off(patch['site']) + len(raw)] = raw
    struct.pack_into('>I', data, image.CHECKSUM_OFFSET, image.checksum(data))

    spans = [('checksum', image.CHECKSUM_OFFSET, 4),
             ('audio span', off(image.AUDIO_SOURCE), image.AUDIO_LENGTH),
             ('audio record helper', off(image.SCATTER_TABLE + 16 * 4) + 12, 4),
             ('loader records', off(RECORD_CODE), 32),
             ('table end pointer', off(image.SCATTER_END_LITERAL), 4)]
    spans += [(f"site {p['name']}", off(p['site']), len(bytes.fromhex(p['patch']))) for p in layout.main_patches]
    allowed = set()
    for _, start, size in spans:
        allowed |= set(range(start, start + size))
    changed = [i for i in range(len(data)) if data[i] != stock[i]]
    if len(data) != len(stock) or not set(changed) <= allowed:
        raise SystemExit('a byte changed outside the planned spans')
    for trailer in (image.MAIN_TRAILER, len(stock) - 8):
        if bytes(data[trailer:trailer + 8]) != bytes(stock[trailer:trailer + 8]):
            raise SystemExit('the version changed')
    return stock, bytes(data), changed, layout, spans


def main():
    diagnostic = '--diagnostic' in sys.argv[1:]
    stock, data, changed, layout, spans = build(diagnostic)
    OUT.mkdir(parents=True, exist_ok=True)
    name = 'L6max-diag.BIN' if diagnostic else 'L6max.BIN'
    (OUT / name).write_bytes(data)
    code_start = CODE_START
    manifest = dict(
        what="stock L6max v1.10 with the stereo AUX send, its AUX 1 hold and the linked AUX limiters: "
             "the mixer starts mono, the hold turns the stereo pair on until the power goes off, and in stereo "
             "both AUX lights stay lit",
        diagnostic=diagnostic,
        stock_sha256=hashlib.sha256(stock).hexdigest(),
        image_sha256=hashlib.sha256(data).hexdigest(),
        bytes=len(data),
        layout=dict(
            packed_audio=dict(address=f'{image.AUDIO_SOURCE:#x}', bytes=len(layout.packed_audio)),
            code=dict(address=f'{code_start:#x}', bytes=len(layout.code), hex=layout.code.hex()),
            globals=dict(address=f'{layout.globals_start:#x}', bytes=layout.globals_size),
            packed_code=dict(address=f'{layout.packed_code_start:#x}', bytes=len(layout.packed_code)),
            span=dict(address=f'{image.AUDIO_SOURCE:#x}', bytes=image.AUDIO_LENGTH, fill='0xff'),
            symbols={name: f'{layout.names[name]:#x}' for name in SYMBOLS + (DIAG_SYMBOLS if diagnostic else ())}),
        loader_records=[
            dict(slot=4, what='the audio code, now a decode record', helper=f'{image.DECODE:#x}'),
            dict(slot=11, what='the added code', source=f'{layout.packed_code_start:#x}',
                 destination=f'{code_start:#x}', bytes=len(layout.code), helper=f'{image.DECODE:#x}'),
            dict(slot=12, what="the added code's globals", destination=f'{layout.globals_start:#x}',
                 bytes=layout.globals_size, helper=f'{image.ZERO:#x}')],
        main_patches=[dict(name=p['name'], site=f"{p['site']:#x}", kind=p['kind'], symbol=p['symbol'],
                           target=f"{p['target']:#x}", original=p['original'], patch=p['patch'], what=p['what'])
                      for p in layout.main_patches],
        audio_patches=[dict(name=p['name'], site=f"{p['site']:#x}", symbol=p['symbol'], target=f"{p['target']:#x}",
                            original=p['original'], patch=p['patch'], what=p['what'])
                       for p in layout.audio_patches],
        stock_calls={f'{address:#x}': what for address, what in CALLS.items()},
        table_end=f'{image.SCATTER_TABLE_END:#x}',
        new_table_end=f'{NEW_TABLE_END:#x}',
        changed_spans=[dict(what=what, offset=f'{start:#x}', bytes=size) for what, start, size in spans],
        changed_bytes=len(changed),
        restore='copy the stock L6max.bin to the card as L6max.BIN and update with PLAY/STOP held at power-on')
    manifest_name = 'manifest-diag.json' if diagnostic else 'manifest.json'
    (OUT / manifest_name).write_text(json.dumps(manifest, indent=1) + '\n')
    print(f'wrote {(OUT / name).relative_to(image.ROOT)}  sha256 {manifest["image_sha256"]}')
    for row in manifest['changed_spans']:
        print(f'  {row["what"]:18s} {row["offset"]}  {row["bytes"]} bytes')
    print(f'  {len(changed)} bytes differ from stock')


if __name__ == '__main__':
    main()
