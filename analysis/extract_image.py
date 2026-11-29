#!/usr/bin/env python3
"""Rebuild the scanned image from a capture (offline).

Concatenates all bulk-IN data from EP 0x81 (docs/PROTOCOL.md 7.1/7.2), reshapes it to
8-bit RGB lines and optionally applies the corrections the Windows driver applies:
colour line alignment (7.3), left-right mirror (7.1) and a display gamma.

Use a VirtualBox capture for complete data; usbmon captures have every bulk URB cut
at 245 760 bytes (missing bytes are filled with magenta so the gaps are visible).

Usage:
    python3 analysis/extract_image.py captures/<file>.pcapng --dpi 300 --out raw.png
           [--align] [--mirror] [--gamma 2.1]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import decode  # noqa: E402

EP_IMAGE_IN = 0x81          # PROTOCOL.md 1: bulk IN endpoint
BYTES_PER_PIXEL = 3         # PROTOCOL.md 7.1: 8-bit RGB, pixel-interleaved
FEED_WIDTH_IN = 8.5         # PROTOCOL.md 7.1: full feed width is delivered
LINESPACE_1200 = 24         # PROTOCOL.md 7.3: colour line offset at 1200 dpi (model file LINESPACE)
GAP_FILL = (255, 0, 255)    # marks bytes missing from truncated usbmon URBs


def load_transfers(path: str) -> list[decode.Transfer]:
    recs = list(decode.read_pcapng(path))
    if decode.looks_like_vbox(recs):
        addrs = decode.find_address_vbox(recs, 0x07B3, 0x143D)
        return decode.pair_vbox(recs, addrs)
    rows = decode.run_tshark(path)
    return decode.pair(rows, decode.find_address(rows, 0x07B3, 0x143D))


def raw_image(transfers: list[decode.Transfer], dpi: int) -> tuple[np.ndarray, int]:
    """Return (H x W x 3 uint8 image, number of missing bytes)."""
    data, valid = bytearray(), bytearray()
    for t in transfers:
        if t.kind == "BULK" and t.dir == "IN" and t.ep == EP_IMAGE_IN:
            got = bytes.fromhex(t.data)
            full = t.length if t.length is not None else len(got)
            data += got + bytes(full - len(got))
            valid += b"\x01" * len(got) + b"\x00" * (full - len(got))
    width = int(FEED_WIDTH_IN * dpi)
    line = width * BYTES_PER_PIXEL
    n = len(data) // line * line
    img = np.frombuffer(bytes(data[:n]), np.uint8).reshape(-1, width, 3).copy()
    mask = np.frombuffer(bytes(valid[:n]), np.uint8).reshape(-1, width, 3)
    img[mask == 0] = 0
    for ch, v in enumerate(GAP_FILL):
        img[..., ch][mask[..., ch] == 0] = v
    return img, int((mask == 0).sum())


def align_colours(img: np.ndarray, dpi: int) -> np.ndarray:
    """R shows the document line 2k raw lines later than B, G k lines later (PROTOCOL.md 7.3)."""
    k = LINESPACE_1200 * dpi // 1200
    n = img.shape[0] - 2 * k
    out = np.empty((n,) + img.shape[1:], np.uint8)
    out[..., 0] = img[2 * k:2 * k + n, :, 0]
    out[..., 1] = img[k:k + n, :, 1]
    out[..., 2] = img[:n, :, 2]
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("capture")
    ap.add_argument("--dpi", type=int, required=True, choices=[300, 600])
    ap.add_argument("--out", required=True)
    ap.add_argument("--align", action="store_true", help="correct the colour line offset")
    ap.add_argument("--mirror", action="store_true", help="mirror left-right like the Windows output")
    ap.add_argument("--gamma", type=float, default=None, help="apply display gamma, e.g. 2.1")
    args = ap.parse_args()

    img, missing = raw_image(load_transfers(args.capture), args.dpi)
    print(f"{img.shape[1]} x {img.shape[0]} px, {missing} bytes missing (truncated URBs)", file=sys.stderr)
    if args.align:
        img = align_colours(img, args.dpi)
    if args.mirror:
        img = img[:, ::-1]
    if args.gamma:
        img = (255 * (img / 255.0) ** (1 / args.gamma)).round().astype(np.uint8)
    Image.fromarray(np.ascontiguousarray(img)).save(args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
