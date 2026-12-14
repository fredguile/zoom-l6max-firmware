#!/usr/bin/env python3
"""First-pass address map from Zoom's L6 v1.20 to the L6max v1.10.

The two firmwares are the same codebase built for different mixers, so most
functions exist in both with the same instructions in a different place. This
tool lines the two instruction streams up and reports where each L6 address in
l6_stereo_aux_sites.json lands in the L6max image. It reads both stock files
and writes tools/firmware/l6_to_l6max_map.json, which holds addresses only.

  python tools/firmware/map_l6_to_l6max.py --l6 Reference/L6_v1.20_E/L6.BIN
  python tools/firmware/map_l6_to_l6max.py --sites tools/firmware/l6_bringup_sites.json \
      --out tools/firmware/l6_to_l6max_bringup_map.json

What the answers mean:

- A patch, call or audio site that lines up is a strong lead. The instructions
  around it are the same in both images, so the L6max address is very likely
  the same function.
- A site that does not line up has to be found by reading the L6max code.
- A data address is a candidate. It comes from the constants that the lined-up
  instructions load, and it has to be checked by hand.
"""
import argparse, bisect, collections, hashlib, json, re, struct, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import l6max_image as l6max
from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB, CS_MODE_MCLASS

HERE = Path(__file__).resolve().parent
SITES = HERE / 'l6_stereo_aux_sites.json'
OUT = HERE / 'l6_to_l6max_map.json'

L6 = dict(sha256='0517813eca54f29f6bb70d2010d9b34642c16613bea3e7c8c9e6d73bf1c5ba60',
          bias=0x80000e00, base=0x80001000, code=(0x80001400, 0x800a7fc0),
          audio_source=0x800aac08, audio_length=0xd6e4, audio_dest=0x20220000)
L6MAX = dict(bias=l6max.BIAS, base=l6max.LOAD_BASE, code=(l6max.LOAD_BASE + 0x400, l6max.SCATTER_TABLE),
             audio_source=l6max.AUDIO_SOURCE, audio_length=l6max.AUDIO_LENGTH, audio_dest=l6max.AUDIO_DEST)

BRANCH = re.compile(r'^(b|bl|blx|b\.w|bl\.w|cbz|cbnz|b[a-z]{2}(\.w)?)$')


def norm(mnemonic, op):
    """An instruction without the parts that move when code is laid out again."""
    if BRANCH.match(mnemonic):
        op = re.sub(r'#0x[0-9a-f]+', '#T', op)
    elif mnemonic in ('movw', 'movt'):
        op = re.sub(r'#(0x[0-9a-f]+|\d+)', '#I', op)
    elif 'pc' in op or mnemonic == 'adr':
        op = re.sub(r'#(-?0x[0-9a-f]+|-?\d+)', '#P', op)
    return mnemonic + ' ' + op


class Code:
    """One image's instructions, from the start of its code to its loader table."""

    def __init__(self, data, spec):
        self.data, self.spec = data, spec
        start, end = spec['code']
        md = Cs(CS_ARCH_ARM, CS_MODE_THUMB | CS_MODE_MCLASS)
        md.skipdata = True
        self.ins = list(md.disasm_lite(data[start - spec['bias']:end - spec['bias']], start))
        self.addr = [i[0] for i in self.ins]
        self.index = {a: n for n, a in enumerate(self.addr)}
        self.tokens = [norm(m, o) for _, _, m, o in self.ins]

    def bytes_at(self, address, length):
        return self.data[address - self.spec['bias']:address - self.spec['bias'] + length]

    def constant(self, n):
        """The value instruction n loads, as a literal or as a movw/movt pair."""
        a, _, m, o = self.ins[n]
        literal = re.match(r'(\w+), \[pc, #(0x[0-9a-f]+|\d+)\]', o)
        if m.startswith('ldr') and literal:
            p = ((a + 4) & ~3) + int(literal[2], 0)
            if self.spec['base'] <= p < self.spec['code'][1]:
                return struct.unpack_from('<I', self.data, p - self.spec['bias'])[0]
        if m == 'movw':
            reg, lo = o.split(', #')
            for k in range(n + 1, min(n + 8, len(self.ins))):
                if self.ins[k][2] == 'movt' and self.ins[k][3].startswith(reg + ','):
                    return int(self.ins[k][3].split('#')[1], 0) << 16 | int(lo, 0)
        return None


def chain(pairs):
    """The longest run of pairs whose two coordinates both increase."""
    tails, ends, prev = [], [], [None] * len(pairs)
    for i, (_, b) in enumerate(pairs):
        j = bisect.bisect_left(tails, b)
        if j == len(tails):
            tails.append(b)
            ends.append(i)
        else:
            tails[j] = b
            ends[j] = i
        prev[i] = ends[j - 1] if j else None
    out, i = [], ends[-1]
    while i is not None:
        out.append(pairs[i])
        i = prev[i]
    return out[::-1]


def align(old, new, k=8):
    """Instruction index in old -> instruction index in new.

    Windows of k normalised instructions that occur once in each image are
    anchors. Between two anchors with the same instruction count the
    instructions correspond one to one.
    """
    count = lambda t: collections.Counter(tuple(t[n:n + k]) for n in range(len(t) - k))
    co, cn = count(old.tokens), count(new.tokens)
    where = {tuple(new.tokens[n:n + k]): n for n in range(len(new.tokens) - k) if cn[tuple(new.tokens[n:n + k])] == 1}
    pairs = [(n, where[g]) for n in range(len(old.tokens) - k) if co[g := tuple(old.tokens[n:n + k])] == 1 and g in where]
    ordered = chain(pairs)
    mapping = {}
    for (a1, b1), (a2, b2) in zip(ordered, ordered[1:] + [ordered[-1]]):
        mapping[a1] = b1
        if a2 - a1 == b2 - b1 and all(old.tokens[a1 + d] == new.tokens[b1 + d] for d in range(a2 - a1)):
            for d in range(1, a2 - a1):
                mapping[a1 + d] = b1 + d
    return mapping


def runs_of(mapping, old, new):
    """The contiguous aligned stretches, longest first."""
    out, start, prev = [], None, None
    for n in sorted(mapping):
        if prev is None or n != prev + 1:
            if start is not None:
                out.append((prev - start + 1, start, prev))
            start = n
        prev = n
    out.append((prev - start + 1, start, prev))
    out.sort(reverse=True)
    return [dict(l6=[f'{old.addr[a]:#010x}', f'{old.addr[b]:#010x}'],
                 l6max=[f'{new.addr[mapping[a]]:#010x}', f'{new.addr[mapping[b]]:#010x}'],
                 instructions=count) for count, a, b in out]


def data_pairs(mapping, old, new):
    """L6 value -> the L6max value the lined-up instructions load instead, with votes."""
    votes = collections.defaultdict(collections.Counter)
    for a, b in mapping.items():
        c, c2 = old.constant(a), new.constant(b)
        if c is None or c2 is None:
            continue
        # A movw whose low half stayed while the high half moved is an offset
        # loaded next to an unrelated movt, not an address.
        if c != c2 and (c - c2) & 0xffff == 0 and old.ins[a][2] == 'movw':
            continue
        votes[c][c2] += 1
    return votes


def audio_map(old, new, k=16):
    """Offset in the L6 audio code -> offset in the L6max audio code."""
    def unique(blob):
        seen = {}
        for i in range(len(blob) - k + 1):
            seen.setdefault(blob[i:i + k], []).append(i)
        return {w: p[0] for w, p in seen.items() if len(p) == 1}
    a, b = unique(old), unique(new)
    pairs = sorted((i, b[w]) for w, i in a.items() if w in b)
    ordered = chain(pairs)
    mapping = {}
    for (a1, b1), (a2, b2) in zip(ordered, ordered[1:] + [ordered[-1]]):
        if a2 > a1 and a2 - a1 == b2 - b1:
            for d in range(a2 - a1):
                mapping[a1 + d] = b1 + d
    return mapping, len(pairs), len(ordered)


def detector_hits(new_audio, original):
    """Where the L6's limiter detector loop occurs in the L6max audio code.

    The loop is three instructions: load the sample, call the absolute-value
    helper, compare with the envelope. Only the call's target moves between
    the two builds, so its four bytes are checked as a call and not compared.
    A Thumb-2 call is two halfwords, 0xf000-0xf7ff then 0xd000-0xffff, and the
    bytes are little-endian, so the two high bytes are at offsets 5 and 7.
    """
    hits = []
    for i in range(len(new_audio) - 12):
        if (new_audio[i:i + 4] == original[:4] and new_audio[i + 8:i + 12] == original[8:12]
                and new_audio[i + 5] & 0xf8 == 0xf0 and new_audio[i + 7] & 0xd0 == 0xd0):
            hits.append(i)
    return hits


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--l6', default=str(l6max.ROOT / 'Reference/L6_v1.20_E/L6.BIN'), help="Zoom's L6 v1.20 L6.BIN")
    parser.add_argument('--sites', default=str(SITES), help='a JSON list of L6 v1.20 addresses to place')
    parser.add_argument('--out', default=str(OUT), help='where to write the map')
    args = parser.parse_args()

    l6_data = Path(args.l6).read_bytes()
    if hashlib.sha256(l6_data).hexdigest() != L6['sha256']:
        raise SystemExit(f'{args.l6}: this is not Zoom\'s L6 v1.20 image')
    l6max_data = l6max.load()

    old, new = Code(l6_data, L6), Code(l6max_data, L6MAX)
    mapping = align(old, new)
    votes = data_pairs(mapping, old, new)

    def audio_of(data, spec):
        start = spec['audio_source'] - spec['bias']
        return data[start:start + spec['audio_length']]
    old_audio, new_audio = audio_of(l6_data, L6), audio_of(l6max_data, L6MAX)
    amap, anchors, audio_chain = audio_map(old_audio, new_audio)

    sites = json.loads(Path(args.sites).read_text())['sites']
    results, lines = [], []
    for site in sites:
        address = int(site['address'], 16)
        kind = site['kind']
        row = dict(name=site['name'], kind=kind, l6=f'{address:#010x}', use=site['use'])
        line = f'  {kind:6s} {site["name"]:14s} {address:#010x} -> '
        if kind == 'audio':
            original = old_audio[address - L6['audio_dest']:address - L6['audio_dest'] + 12]
            hits = detector_hits(new_audio, original)
            row['detector_pattern_hits'] = [f'{L6MAX["audio_dest"] + h:#010x}' for h in hits]
            offset = amap.get(address - L6['audio_dest'])
            if offset is not None:
                row['l6max'] = f'{L6MAX["audio_dest"] + offset:#010x}'
                row['how'] = 'audio bytes lined up'
                row['same_bytes'] = new_audio[offset:offset + 12] == original
            else:
                row['l6max'] = None
                row['how'] = 'not lined up'
            line += f'{row["l6max"] or "-":12s} {row["how"]}'
            if hits:
                line += f'; the detector loop also occurs at {", ".join(row["detector_pattern_hits"])}'
        elif kind == 'data':
            counted = votes.get(address)
            if counted:
                (candidate, count), total = counted.most_common(1)[0], sum(counted.values())
                if len(counted) == 1 or count * 2 > total:
                    row['l6max'] = f'{candidate:#010x}'
                    row['how'] = f'candidate: loaded by lined-up code, {count} of {total} votes'
            row.setdefault('l6max', None)
            row.setdefault('how', 'no constant pair; find by reading the code that uses it')
            line += f'{row["l6max"] or "-":12s} {row["how"]}'
        else:
            length = site.get('length', 4)
            # A call address is a Thumb function pointer, so its low bit is set.
            n = old.index.get(address & ~1 if kind == 'call' else address)
            if n is None:
                row.update(l6max=None, how='not an instruction start in the L6 image')
            elif n not in mapping:
                row.update(l6max=None, how='not lined up')
            else:
                m = mapping[n]
                same = all(old.tokens[n + d] == new.tokens[m + d] for d in range(-3, 4) if n + d in mapping)
                row.update(l6max=f'{new.addr[m]:#010x}', how='lined up' + ('' if same else ' (neighbours differ)'),
                           same_bytes=old.bytes_at(address & ~1, length) == new.bytes_at(new.addr[m], length))
            line += f'{row["l6max"] or "-":12s} {row["how"]}'
            if row['l6max']:
                line += f'; L6 {old.bytes_at(address & ~1, length).hex()} L6max {new.bytes_at(int(row["l6max"], 16), length).hex()}'
        results.append(row)
        lines.append(line)

    runs = runs_of(mapping, old, new)
    report = dict(
        note='L6 v1.20 address -> L6max v1.10 address, written by tools/firmware/map_l6_to_l6max.py. '
             'A lined-up site is a strong lead; a data address is a candidate to check by hand. '
             'Every address is an instruction address; add 1 for a Thumb function pointer.',
        l6_sha256=L6['sha256'], l6max_sha256=l6max.STOCK_SHA256,
        code=dict(l6_instructions=len(old.ins), l6max_instructions=len(new.ins), lined_up=len(mapping),
                  share=round(len(mapping) / len(old.ins), 3), runs=len(runs), longest_runs=runs[:5]),
        audio=dict(l6_bytes=len(old_audio), l6max_bytes=len(new_audio), anchors=anchors, chained=audio_chain,
                   lined_up_bytes=len(amap), share=round(len(amap) / len(old_audio), 3)),
        sites=results)
    out = Path(args.out)
    out.write_text(json.dumps(report, indent=1) + '\n')

    print(f'lined up {len(mapping)} of {len(old.ins)} L6 instructions ({100 * len(mapping) / len(old.ins):.1f}%) in {len(runs)} runs')
    print(f'lined up {len(amap)} of {len(old_audio)} L6 audio bytes ({100 * len(amap) / len(old_audio):.1f}%)')
    for line in lines:
        print(line)
    print(f'wrote {out}')


if __name__ == '__main__':
    main()
