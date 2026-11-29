"""Event-driven image readout (docs/PROTOCOL.md 8a, 8c).

Instead of replaying the captured number of image blocks, read blocks the way the vendor
driver decides them:

  * before each block except the first, wait until reg 0x100 shows "scan running" or
    "end of document" (the vendor reads the first block without that check)
  * when "end of document" is first seen, read the line counter 0x10B..0x10D; the image is
    that many lines plus 2000 lines at 1200 dpi (500 at 300 dpi, 1000 at 600 dpi)
  * read fixed-size blocks; the last header carries the remaining bytes
  * each block = one bulk IN of the length rounded down to 512 bytes + one of the rest

The scan segment is split into the part before the first image header (replayed as captured)
and the stop/idle-restore segment (replayed as captured right after the last block).
"""
from __future__ import annotations

import logging
import struct
import time
from dataclasses import dataclass

from . import commands as C
from .trace import Segment, Step
from .usb_io import Transport

log = logging.getLogger("z300.readout")

BLOCK_WAIT_TIMEOUT_S = 5.0          # longest wait for "running/end" before a block (600 dpi: ~0.15 s)
USB_PACKET = 512                    # PROTOCOL.md 1


class ReadoutError(Exception):
    pass


@dataclass
class ReadoutPlan:
    pre: list[Step]                 # scan segment up to (excluding) the first image header
    addr: int                       # image buffer address from the first captured header
    block_len: int                  # captured standard block length (34 lines)
    first_index: int                # wIndex of the first image header
    max_lines: int                  # line count programmed by the scan setup (0x25..0x27)
    line_bytes: int
    extra_lines: int                # lines to read after the document end (8c)


def _is_image_header(s: Step) -> bool:
    return (s.kind == "ctrl_out" and s.req.wValue == C.VAL_BULK_HEADER
            and s.req.wIndex in (C.IDX_IMAGE_READ_FIRST, C.IDX_IMAGE_READ))


def _programmed_line_count(steps: list[Step]) -> int:
    """Value of 0x25..0x27 after the register writes in `steps` (PROTOCOL.md 7.4)."""
    regs: dict[int, int] = {}
    for s in steps:
        if s.kind == "ctrl_out" and s.req.wValue == C.VAL_WRITE_REGISTERS:
            for i in range(0, len(s.data) - 1, 2):
                regs[s.data[i]] = s.data[i + 1]
    value = 0
    for k in range(C.LINE_COUNT_BYTES):
        value = value << 8 | regs.get(C.REG_LINE_COUNT + k, 0)
    return value


def make_plan(scan: Segment, dpi: int, line_bytes: int) -> ReadoutPlan:
    idx = next((i for i, s in enumerate(scan.steps) if _is_image_header(s)), None)
    if idx is None:
        raise ReadoutError(f"{scan.name}: no image header in segment")
    first = scan.steps[idx]
    pre_end = idx
    # the vendor's wait on 0x100 right before the first header belongs to the readout loop
    while pre_end > 0 and scan.steps[pre_end - 1].kind in ("poll", "ctrl_in") \
            and scan.steps[pre_end - 1].req is not None \
            and C.register_of(scan.steps[pre_end - 1].req) == C.REG_SCAN_STATUS:
        pre_end -= 1
    addr, block_len = struct.unpack(C.HEADER_FORMAT, first.data)
    if block_len % line_bytes:
        raise ReadoutError(f"block length {block_len} is not a whole number of lines")
    max_lines = _programmed_line_count(scan.steps[:idx])
    if not max_lines:
        raise ReadoutError(f"{scan.name}: no line count (0x25..0x27) in the scan setup")
    return ReadoutPlan(pre=scan.steps[:pre_end], addr=addr, block_len=block_len,
                       first_index=first.req.wIndex, max_lines=max_lines, line_bytes=line_bytes,
                       extra_lines=C.EXTRA_LINES_AFTER_DOC_END_1200 * dpi // 1200)


def _wait_running_or_end(io: Transport) -> int:
    t_end = time.monotonic() + BLOCK_WAIT_TIMEOUT_S
    while True:
        v = io.read_register(C.REG_SCAN_STATUS)
        if C.poll_satisfied(C.REG_SCAN_STATUS, C.SCAN_STATUS_RUNNING, v):
            return v
        if time.monotonic() > t_end:
            raise ReadoutError(f"reg 0x100 stayed 0x{v:02x} for {BLOCK_WAIT_TIMEOUT_S} s")


def _read_doc_end_lines(io: Transport) -> int:
    value = 0
    for k in range(C.DOC_END_LINES_BYTES):
        value = value << 8 | io.read_register(C.REG_DOC_END_LINES + k)
    return value


def read_image(io: Transport, plan: ReadoutPlan, sink: bytearray) -> None:
    """Read image blocks into `sink` until the document's last line (PROTOCOL.md 8c)."""
    ready = C.Request(C.RT_VENDOR_IN, C.RQ_REGISTER, C.VAL_STATUS, C.IDX_READY, 1)
    total: int | None = None
    got, first = 0, True
    cap = plan.max_lines * plan.line_bytes
    while total is None or got < total:
        # the vendor sends the first header without checking 0x100; later ones after the check
        status = _wait_running_or_end(io) if not first else 0
        if total is None and status & C.SCAN_STATUS_DOC_END == C.SCAN_STATUS_DOC_END:
            doc_lines = _read_doc_end_lines(io)
            total = (doc_lines + plan.extra_lines) * plan.line_bytes
            log.info("end of document after %d lines; image = %d lines (%d bytes)",
                     doc_lines, doc_lines + plan.extra_lines, total)
            if total > cap or total < got:
                raise ReadoutError(f"implausible image length {total} (read {got}, cap {cap})")
            if got >= total:
                break
        n = plan.block_len if total is None else min(plan.block_len, total - got)
        if got + n > cap:
            raise ReadoutError(f"no end of document within the programmed {plan.max_lines} lines")
        index = plan.first_index if first else C.IDX_IMAGE_READ
        io.ctrl_out(C.Request(C.RT_VENDOR_OUT, C.RQ_BUFFER, C.VAL_BULK_HEADER, index, 8),
                    struct.pack(C.HEADER_FORMAT, plan.addr, n))
        if io.ctrl_in(ready) != bytes([C.REPLY_READY]):
            raise ReadoutError("bulk header not acknowledged")
        big = n // USB_PACKET * USB_PACKET
        data = io.bulk_in(big) if big else b""
        if n > big:
            data += io.bulk_in(USB_PACKET)
        if len(data) != n:
            raise ReadoutError(f"block of {n} bytes delivered {len(data)}")
        sink += data
        got += n
        first = False
