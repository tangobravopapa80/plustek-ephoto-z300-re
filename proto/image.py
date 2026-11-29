"""Turn raw bulk-IN data into an image like the Windows driver's output.

Steps (docs/PROTOCOL.md section in brackets):
  1. reshape to 8-bit RGB lines of the full 8.5" feed width        (7.1, 7.2)
  2. align the colour channels by the colour line offset           (7.3)
  3. mirror left-right                                              (7.1)
  4. apply the tone curve measured from the Windows output          (7.5)
  5. optionally crop to the photo (the background is near-black)    (7.1)
"""
from __future__ import annotations

import numpy as np
from PIL import Image

BYTES_PER_PIXEL = 3                 # 7.1
FEED_WIDTH_IN = 8.5                 # 7.1
LINESPACE_1200 = 24                 # 7.3: model file LINESPACE at HWDPI 1200
HWDPI = 1200                        # 7.3
CROP_THRESHOLD = 8                  # 7.1: background mean RGB ≈ 1–2; photo rows/columns are brighter

# 7.5: raw value -> Windows output value, per channel (measured on the 600 dpi scan V6b).
TONE_POINTS_RAW = [0, 5, 10, 20, 40, 80, 120, 160, 200, 240, 255]
TONE_POINTS_OUT = {
    "R": [0, 12, 41, 75, 115, 161, 194, 215, 236, 247, 255],
    "G": [0, 14, 46, 78, 115, 160, 190, 212, 232, 249, 255],
    "B": [0, 6, 35, 68, 103, 154, 182, 210, 230, 247, 255],
}


def line_offset(dpi: int) -> int:
    """Colour line offset k at `dpi` (7.3)."""
    return LINESPACE_1200 * dpi // HWDPI


def line_bytes(dpi: int) -> int:
    """Bytes per raw line (7.1, 7.2)."""
    return int(FEED_WIDTH_IN * dpi) * BYTES_PER_PIXEL


def raw_to_array(raw: bytes, dpi: int) -> np.ndarray:
    width = int(FEED_WIDTH_IN * dpi)
    line = line_bytes(dpi)
    lines = len(raw) // line
    return np.frombuffer(raw[:lines * line], np.uint8).reshape(lines, width, BYTES_PER_PIXEL)


def align_colours(img: np.ndarray, dpi: int) -> np.ndarray:
    """R_out[y] = R[y+2k], G_out[y] = G[y+k], B_out[y] = B[y]  (7.3)"""
    k = line_offset(dpi)
    n = img.shape[0] - 2 * k
    out = np.empty((n,) + img.shape[1:], np.uint8)
    out[..., 0] = img[2 * k:2 * k + n, :, 0]
    out[..., 1] = img[k:k + n, :, 1]
    out[..., 2] = img[:n, :, 2]
    return out


def tone_lut() -> np.ndarray:
    """256 x 3 lookup table interpolated from the measured points (7.5)."""
    x = np.arange(256)
    return np.stack([np.interp(x, TONE_POINTS_RAW, TONE_POINTS_OUT[c]) for c in "RGB"],
                    axis=1).round().astype(np.uint8)


def apply_tone(img: np.ndarray) -> np.ndarray:
    lut = tone_lut()
    out = np.empty_like(img)
    for ch in range(3):
        out[..., ch] = lut[img[..., ch], ch]
    return out


def crop_to_photo(img: np.ndarray) -> np.ndarray:
    m = img.mean(axis=2)
    cols = np.where(m.mean(axis=0) > CROP_THRESHOLD)[0]
    rows = np.where(m.mean(axis=1) > CROP_THRESHOLD)[0]
    if len(cols) == 0 or len(rows) == 0:
        return img
    return img[rows[0]:rows[-1] + 1, cols[0]:cols[-1] + 1]


def process(raw: bytes, dpi: int, *, tone: bool = True, crop: bool = False) -> np.ndarray:
    img = align_colours(raw_to_array(raw, dpi), dpi)[:, ::-1]
    if tone:
        img = apply_tone(img)
    if crop:
        img = crop_to_photo(img)
    return np.ascontiguousarray(img)


def save(img: np.ndarray, path: str, dpi: int) -> None:
    Image.fromarray(img).save(path, dpi=(dpi, dpi))
