#!/usr/bin/env python3
"""The first test image: the stock L6max package with the USB product name and the version string changed.

It shows whether the mixer accepts a modified package and runs it, and whether
the stock package puts it back. Nothing else differs from stock.

  python tools/firmware/build_roundtrip.py

Writes release/roundtrip/L6max.BIN and release/roundtrip/manifest.json. Both
are ignored by git, and so is Zoom's stock file in Reference/.
"""
import hashlib, json, struct, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import l6max_image as image

OUT = image.ROOT / 'release/roundtrip'
NAME = 0xccc66     # file offset of "ZOOM L6max", the copy the USB descriptor tables use
TRAILERS = (0x1a31f8, 0x1a81f8)   # MAIN's trailer and the package's last trailer
CHANGES = (
    (0xccc6f, ord('x'), ord('X'), 'the last letter of the USB product name "ZOOM L6max"'),
    (0x1a31fc, ord('0'), ord('1'), 'the version in MAIN\'s trailer, "0110" becomes "0111"'),
    (0x1a81fc, ord('0'), ord('1'), 'the version in the package\'s last trailer, "0110" becomes "0111"'),
)


def build():
    stock = image.load()
    data = bytearray(stock)
    if bytes(data[NAME:NAME + 10]) != b'ZOOM L6max':
        raise SystemExit('the product name is not where it was measured; re-check docs/image-layout.md')
    for trailer in TRAILERS:
        if bytes(data[trailer:trailer + 8]) != struct.pack('<I', image.MAIN_LENGTH) + b'0110':
            raise SystemExit(f'{trailer:#x} does not hold the stock length and version')
    for offset, old, new, _ in CHANGES:
        if data[offset] != old:
            raise SystemExit(f'{offset:#x} is {data[offset]:#x}, not {old:#x}')
        data[offset] = new
    struct.pack_into('>I', data, image.CHECKSUM_OFFSET, image.checksum(data))
    changed = [i for i in range(len(data)) if data[i] != stock[i]]
    allowed = {offset for offset, *_ in CHANGES} | set(range(image.CHECKSUM_OFFSET, image.CHECKSUM_OFFSET + 4))
    if not set(changed) <= allowed or len(data) != len(stock):
        raise SystemExit(f'the image differs from stock at {changed}, which is more than the planned bytes')
    return stock, bytes(data), changed


def main():
    stock, data, changed = build()
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / 'L6max.BIN').write_bytes(data)
    manifest = dict(
        what='stock L6max v1.10 with the USB product name in upper case and the version string at 1.11',
        stock_sha256=hashlib.sha256(stock).hexdigest(),
        image_sha256=hashlib.sha256(data).hexdigest(),
        bytes=len(data),
        changed=[dict(offset=f'{i:#x}', stock=f'{stock[i]:#04x}', image=f'{data[i]:#04x}') for i in changed],
        restore='copy the stock L6max.bin to the card as L6max.BIN and update again')
    (OUT / 'manifest.json').write_text(json.dumps(manifest, indent=1) + '\n')
    print(f'wrote {(OUT / "L6max.BIN").relative_to(image.ROOT)}  sha256 {manifest["image_sha256"]}')
    for row in manifest['changed']:
        print(f'  {row["offset"]}: {row["stock"]} -> {row["image"]}')


if __name__ == '__main__':
    main()
