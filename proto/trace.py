"""Turn a captured segment of vendor-driver traffic into replayable steps.

The prototype only sends what the vendor driver sent (CLAUDE.md hardware rules). A segment
is a frame range of a usbmon capture (segments.toml). Changes made to the captured stream:

* SPI-flash requests are dropped (commands.is_flash_access, PROTOCOL.md 5), together with the
  ready poll that directly follows a dropped write (it acknowledges that write, PROTOCOL.md 3.3;
  polled without a preceding write it answers 0xAA instead of 0x55).
* Runs of >= 2 consecutive reads of the same register become one Poll step that reads the
  register until it shows the value the vendor driver saw last before moving on
  (the vendor driver was waiting for that value).
* Standard USB requests and interrupt transfers are dropped (handled by the USB stack).

Everything else, including request order and payload bytes, is kept exactly.
"""
from __future__ import annotations

import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from . import commands as C

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "analysis"))
import decode  # noqa: E402

SEGMENTS_FILE = Path(__file__).resolve().parent / "segments.toml"


@dataclass
class Step:
    kind: str                       # ctrl_out, ctrl_in, poll, bulk_out, bulk_in
    t: float                        # time relative to segment start in the capture (s)
    frame: int                      # source frame (submit)
    req: C.Request | None = None
    data: bytes = b""               # ctrl_out / bulk_out payload; ctrl_in/poll: recorded reply
    length: int = 0                 # bulk_in length / ctrl_in wLength
    expect: bytes | None = None     # ctrl_in: reply that must be seen (ready polls)
    reg: int | None = None          # poll: register
    until: int | None = None        # poll: value to wait for
    observed: list[int] = field(default_factory=list)   # poll: values seen by vendor driver
    observed_s: float = 0.0         # poll: how long the vendor driver polled

    def describe(self) -> str:
        """One line, diffable against `analysis/decode.py` output."""
        if self.kind == "poll":
            return (f"POLL reg 0x{self.reg:03x} until 0x{self.until:02x} "
                    f"(vendor: {len(self.observed)} reads, {self.observed_s:.2f} s)")
        if self.kind in ("ctrl_out", "ctrl_in"):
            r = self.req
            d = "OUT" if self.kind == "ctrl_out" else "IN "
            extra = self.data.hex() if self.kind == "ctrl_out" else (
                f"expect {self.expect.hex()}" if self.expect else "")
            return (f"CTRL {d} rt={r.bmRequestType:02x} rq={r.bRequest:02x} v={r.wValue:04x} "
                    f"i={r.wIndex:04x} l={r.wLength:<5d} {extra}")
        if self.kind == "bulk_out":
            return f"BULK OUT ep{C.EP_BULK_OUT:02x} n={len(self.data)} {self.data[:16].hex()}…"
        return f"BULK IN  ep{C.EP_BULK_IN:02x} n={self.length}"


@dataclass
class Segment:
    name: str
    capture: str
    dpi: int | None
    steps: list[Step]
    dropped_flash: int
    # all vendor transfers in range, in order, with their recorded replies (for simulation)
    recorded: list[decode.Transfer]


def load_segment_config(name: str) -> dict:
    with open(SEGMENTS_FILE, "rb") as f:
        cfg = tomllib.load(f)
    if name not in cfg:
        raise KeyError(f"segment {name!r} not in {SEGMENTS_FILE}")
    seg = cfg[name]
    if not seg.get("first_frame") or not seg.get("last_frame"):
        raise ValueError(f"segment {name!r} has no frame range yet (segments.toml)")
    return seg


def _transfers(capture: Path) -> list[decode.Transfer]:
    recs = list(decode.read_pcapng(str(capture)))
    if decode.looks_like_vbox(recs):
        raise ValueError(f"{capture} is a VirtualBox capture; control OUT data is incomplete there")
    rows = decode.run_tshark(str(capture))
    addrs = decode.find_address(rows, C.USB_VID, C.USB_PID)
    return decode.pair(rows, addrs)


def _req(t: decode.Transfer) -> C.Request:
    return C.Request(t.bmRequestType, t.bRequest, t.wValue, t.wIndex, t.wLength)


def load_segment(name: str) -> Segment:
    cfg = load_segment_config(name)
    capture = ROOT / cfg["capture"]
    f0, f1 = cfg["first_frame"], cfg["last_frame"]
    all_tr = [t for t in _transfers(capture) if f0 <= t.frame <= f1]
    vendor = [t for t in all_tr
              if (t.kind == "CTRL" and t.bmRequestType in (C.RT_VENDOR_OUT, C.RT_VENDOR_IN))
              or (t.kind == "BULK" and t.ep in (C.EP_BULK_IN, C.EP_BULK_OUT))]
    if not vendor:
        raise ValueError(f"segment {name!r}: no vendor transfers in frames {f0}-{f1}")
    t0 = vendor[0].t

    steps: list[Step] = []
    dropped = 0
    drop_ready = False      # the ready poll after a dropped write belongs to that write
    for tr in vendor:
        if drop_ready and tr.kind == "CTRL" and tr.dir == "IN" \
                and (tr.bRequest, tr.wValue, tr.wIndex) == (C.RQ_REGISTER, C.VAL_STATUS, C.IDX_READY):
            drop_ready = False
            dropped += 1
            continue
        drop_ready = False
        if tr.kind == "BULK":
            if tr.dir == "OUT":
                if tr.truncated:
                    raise ValueError(f"frame {tr.frame}: bulk OUT payload truncated in capture")
                steps.append(Step("bulk_out", tr.t - t0, tr.frame, data=bytes.fromhex(tr.data)))
            else:
                steps.append(Step("bulk_in", tr.t - t0, tr.frame, length=tr.length or 0))
            continue
        req = _req(tr)
        if C.is_flash_access(req):
            dropped += 1
            drop_ready = not req.is_in
            continue
        if tr.dir == "OUT":
            if tr.truncated:
                raise ValueError(f"frame {tr.frame}: control OUT payload truncated in capture")
            steps.append(Step("ctrl_out", tr.t - t0, tr.frame, req=req, data=bytes.fromhex(tr.data)))
            continue
        reply = bytes.fromhex(tr.data)
        expect = None
        if req.bRequest == C.RQ_REGISTER and req.wValue == C.VAL_STATUS \
                and req.wIndex in (C.IDX_READY, C.IDX_BULK_DONE):
            expect = reply                    # always the same in every capture so far
        steps.append(Step("ctrl_in", tr.t - t0, tr.frame, req=req, data=reply,
                          length=req.wLength, expect=expect))

    return Segment(name, str(capture), cfg.get("dpi"), _collapse_polls(steps), dropped, vendor)


def _collapse_polls(steps: list[Step]) -> list[Step]:
    out: list[Step] = []
    i = 0
    while i < len(steps):
        s = steps[i]
        reg = C.register_of(s.req) if s.kind == "ctrl_in" and s.req else None
        j = i
        while reg is not None and j + 1 < len(steps) and steps[j + 1].kind == "ctrl_in" \
                and steps[j + 1].req == s.req:
            j += 1
        if reg is not None and j > i:
            run = steps[i:j + 1]
            vals = [r.data[0] for r in run]
            out.append(Step("poll", s.t, s.frame, req=s.req, reg=reg, until=vals[-1],
                            observed=vals, observed_s=run[-1].t - s.t))
            i = j + 1
        else:
            out.append(s)
            i += 1
    return out
