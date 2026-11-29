#!/usr/bin/env python3
"""Plustek ePhoto Z300 prototype: replay the vendor driver's observed command sequences.

Modes:
  --plan        print the exact command sequence that would be sent (for approval); no USB
  --sim         run everything against the recorded captures (offline test); no USB
  --hardware    talk to the real scanner. Only after Torben has approved the plan
                (CLAUDE.md: ask before running anything that talks to the scanner).

Flow (docs/PROTOCOL.md): init (3, 4) -> wait for paper at the entry sensor (8a) ->
scan segment (7, 8) -> image (7.1-7.5). On any error or Ctrl-C during the scan the
vendor's stop/idle-restore sequence is replayed (cleanup path), then the interface is
released.

Run from the repository root:
  python3 -m proto.scan --plan --dpi 300
  python3 -m proto.scan --sim --dpi 300 --out sim.png
  python3 -m proto.scan --hardware --until-paper --log usb.log      (stage 1: no motor)
  python3 -m proto.scan --hardware --dpi 300 --out scan.png --log usb.log
"""
from __future__ import annotations

import argparse
import logging
import statistics
import sys
import time
from collections import Counter

from . import commands as C
from . import image
from . import readout
from .trace import Segment, Step, load_segment
from .usb_io import SimTransport, Transport

log = logging.getLogger("z300")

PAPER_WAIT_TIMEOUT_S = 120.0
POLL_TIMEOUT_MIN_S = 2.0
POLL_TIMEOUT_FACTOR = 3.0
USB_PACKET = 512                     # PROTOCOL.md 1: bulk wMaxPacketSize


class ScanAborted(Exception):
    pass


class Runner:
    def __init__(self, transport: Transport, realtime: bool) -> None:
        self.io = transport
        self.realtime = realtime
        self.image_data = bytearray()

    def run(self, seg: Segment, *, cleanup: bool = False) -> None:
        log.info("segment %s: %d steps%s", seg.name, len(seg.steps), " (cleanup)" if cleanup else "")
        start, delay = time.monotonic(), 0.0
        for step in seg.steps:
            if self.realtime:                       # never run faster than the vendor driver
                slot = start + step.t + delay
                now = time.monotonic()
                if now < slot:
                    time.sleep(slot - now)
                else:
                    delay += now - slot
            try:
                self._step(step)
            except Exception as e:
                if not cleanup:
                    raise
                log.warning("cleanup: frame %d %s failed: %s", step.frame, step.kind, e)

    def _step(self, s: Step) -> None:
        if s.kind == "ctrl_out":
            self.io.ctrl_out(s.req, s.data)
        elif s.kind == "ctrl_in":
            reply = self.io.ctrl_in(s.req)
            if s.expect is not None and reply != s.expect:
                raise ScanAborted(f"frame {s.frame}: expected {s.expect.hex()}, got {reply.hex()}")
        elif s.kind == "bulk_out":
            self.io.bulk_out(s.data)
        elif s.kind == "bulk_in":
            want = -(-s.length // USB_PACKET) * USB_PACKET
            data = self.io.bulk_in(want)
            if len(data) != s.length:
                raise ScanAborted(f"frame {s.frame}: bulk IN {len(data)} bytes, expected {s.length}")
            self.image_data += data
        elif s.kind == "poll":
            self._poll(s)
        else:
            raise ValueError(s.kind)

    def _poll(self, s: Step) -> None:
        n = len(s.observed)
        interval = s.observed_s / (n - 1) if n > 1 else 0.0
        timeout = max(POLL_TIMEOUT_MIN_S, POLL_TIMEOUT_FACTOR * s.observed_s)
        t_end = time.monotonic() + timeout
        while True:
            v = self.io.read_register(s.reg)
            if C.poll_satisfied(s.reg, s.until, v):
                return
            if time.monotonic() > t_end:
                raise ScanAborted(f"frame {s.frame}: reg 0x{s.reg:03x} stayed 0x{v:02x}, "
                                  f"waited {timeout:.1f} s for 0x{s.until:02x}")
            if interval and self.realtime:
                time.sleep(interval)

    def wait_for_paper(self) -> None:
        """Poll the entry sensor like the vendor driver (PROTOCOL.md 6, 8a)."""
        log.info("insert the photo (waiting up to %.0f s)", PAPER_WAIT_TIMEOUT_S)
        t_end = time.monotonic() + PAPER_WAIT_TIMEOUT_S
        while time.monotonic() < t_end:
            if not self.io.read_register(C.REG_IO_STATUS) & C.PAPER_PRESENT_MASK:
                log.info("paper detected")
                return
            time.sleep(C.IDLE_POLL_INTERVAL_S)
        raise ScanAborted("no paper inserted")


def print_plan(segs: list[tuple[str, Segment]]) -> None:
    for role, seg in segs:
        kinds = Counter(s.kind for s in seg.steps)
        print(f"\n## {role}: segment `{seg.name}` from {seg.capture}")
        print(f"#  {len(seg.steps)} steps {dict(kinds)}; {seg.dropped_flash} flash requests dropped")
        for s in seg.steps:
            print(f"{s.frame:6d} {s.t:8.3f}  {s.describe()}")
        if role == "init":
            print(f"\n## wait for paper: read reg 0x{C.REG_IO_STATUS:03x} every "
                  f"{C.IDLE_POLL_INTERVAL_S*1000:.0f} ms until bit 0x{C.PAPER_PRESENT_MASK:02x} "
                  f"is clear (max {PAPER_WAIT_TIMEOUT_S:.0f} s)")


def _run_scan(r: Runner, seg: dict, dpi: int, event_driven: bool) -> None:
    """Scan segment: fixed replay, or pre-part + event-driven readout + stop segment (8c)."""
    if not event_driven:
        r.run(seg["scan"])
        return
    plan = readout.make_plan(seg["scan"], dpi, image.line_bytes(dpi))
    r.run(Segment(seg["scan"].name + ":setup", seg["scan"].capture, dpi, plan.pre, 0, []))
    try:
        readout.read_image(r.io, plan, r.image_data)
    except readout.ReadoutError as e:
        raise ScanAborted(str(e)) from e
    r.run(seg["cleanup"])                     # vendor stop + idle restore (normal end)


def simulate(segs: list[tuple[str, Segment]], dpi: int = 300, event_driven: bool = False) -> bytes:
    data = bytearray()
    seg_by_role = dict(segs)
    for role, seg in segs:
        if role == "cleanup":
            continue
        sim = SimTransport(seg.recorded)
        r = Runner(sim, realtime=False)
        if role == "scan":
            _run_scan(r, seg_by_role, dpi, event_driven)
        else:
            r.run(seg)
        expected_out = sum(1 for t in seg.recorded if t.dir == "OUT" and not (
            t.kind == "CTRL" and C.is_flash_access(C.Request(t.bmRequestType, t.bRequest,
                                                             t.wValue, t.wIndex, t.wLength))))
        if sim.sent_out != expected_out:
            raise ScanAborted(f"{seg.name}: sent {sim.sent_out} OUT transfers, recorded {expected_out}")
        log.info("%s: simulation OK, %d OUT transfers identical to the capture", seg.name, sim.sent_out)
        data += r.image_data
    return bytes(data)


class PartialScan(ScanAborted):
    def __init__(self, msg: str, data: bytes) -> None:
        super().__init__(msg)
        self.data = data


def run_hardware(segs: list[tuple[str, Segment]], until_paper: bool, dpi: int = 300,
                 event_driven: bool = False) -> bytes:
    from .usb_io import UsbTransport
    seg = dict(segs)
    io = UsbTransport()
    r = Runner(io, realtime=True)
    try:
        r.run(seg["init"])
        r.wait_for_paper()
        if until_paper:
            log.info("stage 1 done: paper sensor works; no scan started. Remove the photo.")
            return b""
        try:
            _run_scan(r, seg, dpi, event_driven)
        except BaseException as e:                       # incl. KeyboardInterrupt
            log.error("scan aborted (%s); running stop/idle-restore sequence", e)
            r.run(seg["cleanup"], cleanup=True)
            raise PartialScan(str(e), bytes(r.image_data)) from e
        return bytes(r.image_data)
    finally:
        io.close()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--plan", action="store_true")
    mode.add_argument("--sim", action="store_true")
    mode.add_argument("--hardware", action="store_true")
    ap.add_argument("--dpi", type=int, choices=[300, 600], default=300)
    ap.add_argument("--out", help="output image (PNG)")
    ap.add_argument("--raw-out", help="also save the raw bulk data")
    ap.add_argument("--crop", action="store_true", help="crop to the photo")
    ap.add_argument("--log", help="write a DEBUG log of all USB traffic to this file")
    ap.add_argument("--event-driven", action="store_true",
                    help="read until the end of the document (PROTOCOL.md 8c) instead of the "
                         "captured number of blocks")
    ap.add_argument("--scan-segment", help="override the scan segment (validation only)")
    ap.add_argument("--stop-segment", help="override the stop segment (validation only)")
    ap.add_argument("--until-paper", action="store_true",
                    help="stage 1: init, wait for the paper sensor, then stop (no scan, no motor)")
    args = ap.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if args.log:
        fh = logging.FileHandler(args.log, mode="w")
        fh.setLevel(logging.DEBUG)
        fh.setFormatter(logging.Formatter("%(relativeCreated)10.1f %(name)s %(message)s"))
        logging.getLogger().addHandler(fh)
        logging.getLogger().setLevel(logging.DEBUG)
        for h in logging.getLogger().handlers[:1]:
            h.setLevel(logging.INFO)

    segs = [("init", load_segment("init")),
            ("scan", load_segment(args.scan_segment or f"scan_{args.dpi}")),
            ("cleanup", load_segment(args.stop_segment or f"stop_{args.dpi}"))]

    if args.plan:
        print_plan(segs)
        return 0
    try:
        raw = (simulate(segs, args.dpi, args.event_driven) if args.sim
               else run_hardware(segs, args.until_paper, args.dpi, args.event_driven))
    except ScanAborted as e:
        log.error("aborted: %s", e)
        if isinstance(e, PartialScan) and e.data and args.raw_out:
            open(args.raw_out + ".partial", "wb").write(e.data)
            log.info("saved %d bytes of partial image data to %s.partial", len(e.data), args.raw_out)
        return 2
    log.info("received %d image bytes", len(raw))
    if args.raw_out:
        open(args.raw_out, "wb").write(raw)
    if args.out:
        img = image.process(raw, args.dpi, crop=args.crop)
        image.save(img, args.out, args.dpi)
        log.info("saved %s (%d x %d)", args.out, img.shape[1], img.shape[0])
    return 0


if __name__ == "__main__":
    sys.exit(main())
