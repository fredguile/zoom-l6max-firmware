"""Zoom's L6max v1.10 firmware package: where everything is, and read-only helpers.

Measured on the stock file on 13 December 2026; docs/image-layout.md says how
each value was found. Nothing in this module writes a file.
"""
import hashlib, struct
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STOCK = ROOT / 'Reference/L6max_v1.10_E/L6max.bin'
STOCK_SHA256 = '4e20f92c9c5131ed082c0feec2b2d7d0445fb576296f11f6dace56a4fc0c9b47'

# Package header, as file offsets.
FLAGS = 0x60             # 0x02: update the system, not the bootloader
HARDWARE_MASK = 0x64     # 0x40: this unit's bit
BOOT_DESCRIPTOR = 0x68   # "BOOT", offset 0x6c, length 0x70; both zero in stock
MAIN_DESCRIPTOR = 0x74   # "MAIN", offset 0x78, length 0x7c
COMPONENT_HEADER = 0x100 # "L6max Main Data"
CHECKSUM_OFFSET = 0x1fc  # big-endian byte sum of the file from MAIN_OFFSET on
MAIN_OFFSET = 0x200      # MAIN's first byte

# MAIN, the part the bootloader copies to RAM. The rest of MAIN's span is
# reserved (0xff) and the panel MCU's image follows it.
LOAD_BASE = 0x80000000
BIAS = LOAD_BASE - MAIN_OFFSET            # runtime address = file offset + BIAS
MAIN_LENGTH = 0x107fe8
MAIN_END = MAIN_OFFSET + MAIN_LENGTH      # 0x1081e8
MAIN_TRAILER = 0x1a31f8                   # length and version, ends MAIN's span
PANEL_OFFSET = 0x1a3200                   # the panel image, up to the end of the file
FILE_SIZE = 0x1a8200

# The loader that runs at start-up: its table, the pointer to the table's end,
# and its three helpers.
SCATTER_TABLE = 0x800e8be8
SCATTER_RECORDS = 11
SCATTER_TABLE_END = SCATTER_TABLE + 16 * SCATTER_RECORDS   # 0x800e8c98
SCATTER_END_LITERAL = 0x80000924
SCATTER_LIMIT = 0x800e8d00                # the first record source after the table
DECODE = 0x80000928
COPY = 0x80093e60
ZERO = 0x80093e70
HELPERS = {DECODE: 'decode', COPY: 'copy', ZERO: 'zero'}

# The audio code. It is a plain copy, so its source span is free once the copy
# has run; that span is where added code goes.
AUDIO_SOURCE = 0x800f4a48
AUDIO_DEST = 0x20220000
AUDIO_LENGTH = 0x10428


def load(path=STOCK):
    """The stock package's bytes. Refuses any other file."""
    data = Path(path).read_bytes()
    if hashlib.sha256(data).hexdigest() != STOCK_SHA256:
        raise SystemExit(f'{path}: this is not the stock L6max v1.10 image')
    return data


def u32(data, offset):
    return struct.unpack_from('<I', data, offset)[0]


def offset_of(address):
    return address - BIAS


def address_of(offset):
    return offset + BIAS


def stored_checksum(data):
    return struct.unpack_from('>I', data, CHECKSUM_OFFSET)[0]


def checksum(data):
    return sum(data[MAIN_OFFSET:]) & 0xffffffff


def main_image(data):
    """The bytes the bootloader copies to LOAD_BASE."""
    return data[MAIN_OFFSET:MAIN_END]


def audio_code(data):
    start = offset_of(AUDIO_SOURCE)
    return data[start:start + AUDIO_LENGTH]


def scatter_records(data):
    """The loader's records as (source, destination, length, helper)."""
    start = offset_of(SCATTER_TABLE)
    return [struct.unpack_from('<4I', data, start + 16 * i) for i in range(SCATTER_RECORDS)]
