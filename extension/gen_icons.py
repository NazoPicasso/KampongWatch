#!/usr/bin/env python3
"""Generate pixel-art watchtower icons (16/48/128) for the extension.
Pure stdlib PNG writer — no Pillow needed. Run: python3 gen_icons.py"""
import os, zlib, struct

PALETTE = {
    '.': (0, 0, 0, 0),            # transparent
    '2': (0x5D, 0x2B, 0x14, 255), # roof mid
    '3': (0x6B, 0x3F, 0x2A, 255), # wood dark (edges/stilts)
    '4': (0xA0, 0x66, 0x4F, 255), # wood mid (body)
    '5': (0xFF, 0xD5, 0x6B, 255), # window glow
    '6': (0xC8, 0x47, 0x3E, 255), # flag red
    '7': (0xFF, 0xFF, 0xFF, 255), # pole white
}

GRID = [
    "................",
    ".......76.......",
    ".......766......",
    ".......7........",
    ".....22222......",
    "....2222222.....",
    "...222222222....",
    "...344444443....",
    "...344555443....",
    "...344555443....",
    "...344444443....",
    "...344444443....",
    "...3.4...4.3....",
    "....4.....4.....",
    "....4.....4.....",
    "................",
]
SRC = 16


def png(path, pixels, w, h):
    raw = bytearray()
    for y in range(h):
        raw.append(0)
        for x in range(w):
            raw += bytes(pixels[y * w + x])

    def chunk(typ, data):
        return (struct.pack(">I", len(data)) + typ + data +
                struct.pack(">I", zlib.crc32(typ + data) & 0xffffffff))

    sig = b"\x89PNG\r\n\x1a\n"
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)
    idat = zlib.compress(bytes(raw), 9)
    with open(path, "wb") as f:
        f.write(sig + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b""))


def render(size):
    scale = size // SRC
    px = []
    for y in range(size):
        for x in range(size):
            sx, sy = x // scale, y // scale
            ch = GRID[sy][sx] if sy < SRC and sx < SRC else '.'
            px.append(PALETTE.get(ch, PALETTE['.']))
    return px


os.makedirs("public", exist_ok=True)
for size in (16, 48, 128):
    png(f"public/icon-{size}.png", render(size), size, size)
    print(f"wrote public/icon-{size}.png ({size}x{size})")
