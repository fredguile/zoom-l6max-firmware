#!/usr/bin/env python3
"""The first test image: the stock L6max package with one letter of the USB product name changed.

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
PRODUCT_NAME = 0xc1c8c                 # file offset of "ZOOM L6max", the USB product name
CHANGE = (0xc1c95, ord('x'), ord('X'))  # offset, stock byte, new byte: the last letter, upper case


def build():
    stock = image.load()
    data = bytearray(stock)
    if bytes(data[PRODUCT_NAME:PRODUCT_NAME + 10]) != b'ZOOM L6max':
        raise SystemExit('the product name is not where it was measured; re-check docs/image-layout.md')
    offset, old, new = CHANGE
    if data[offset] != old:
        raise SystemExit(f'{offset:#x} is {data[offset]:#x}, not {old:#x}')
    data[offset] = new
    struct.pack_into('>I', data, image.CHECKSUM_OFFSET, image.checksum(data))
    changed = [i for i in range(len(data)) if data[i] != stock[i]]
    allowed = {offset, *range(image.CHECKSUM_OFFSET, image.CHECKSUM_OFFSET + 4)}
    if not set(changed) <= allowed or len(data) != len(stock):
        raise SystemExit(f'the image differs from stock at {changed}, which is more than the name and the checksum')
    return stock, bytes(data), changed


def main():
    stock, data, changed = build()
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / 'L6max.BIN').write_bytes(data)
    manifest = dict(
        what='stock L6max v1.10 with the last letter of the USB product name in upper case',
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
