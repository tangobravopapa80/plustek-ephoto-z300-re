#!/usr/bin/env python3
"""Decode a USB pcapng capture into a compact, diffable transfer list.

Runs offline on the capture alone. Each USB transfer is printed as one line:
frame number of the submit, relative time, transfer type, endpoint, direction,
setup fields (control only), payload length and data hex.

Two capture formats are supported:

* usbmon   - captured on the Linux host with tshark/dumpcap on usbmonN.
             Parsed with `tshark`. Bulk payloads may be truncated to 245 760
             bytes per URB (usbmon ring limit).
* vbox     - written by the VirtualBox USB sniffer (CaptureFilename extradata).
             Parsed natively, because VirtualBox logs every control transfer as
             separate setup / data / status stages under one URB id, and puts an
             OUT data stage's payload into the 8-byte setup field. Control OUT
             payloads longer than 8 bytes are therefore only partly present.
             Bulk payloads are complete.

Transfers whose payload is incomplete in the capture are flagged with
`truncated` (JSON) / `TRUNC(captured/actual)` (text).

Usage:
    python3 analysis/decode.py captures/<file>.pcapng [--format auto|usbmon|vbox]
                               [--vid 07b3 --pid 143d | --addr N] [--json]
"""
from __future__ import annotations

import argparse
import json
import struct
import subprocess
import sys
from collections.abc import Iterator
from dataclasses import asdict, dataclass

XFER_NAMES = {0: "ISO", 1: "INT", 2: "CTRL", 3: "BULK"}


@dataclass
class Transfer:
    frame: int          # frame number of the (first) submit ('S') packet
    done_frame: int     # frame number of the (last) completion ('C') packet
    t: float
    kind: str           # CTRL / BULK / INT
    ep: int
    dir: str            # OUT / IN
    bmRequestType: int | None = None
    bRequest: int | None = None
    wValue: int | None = None
    wIndex: int | None = None
    wLength: int | None = None
    status: int | None = None
    data: str = ""      # hex of payload (OUT: from submit, IN: from completion)
    length: int | None = None   # actual payload length on the wire, if known
    truncated: bool = False     # payload in the capture is shorter than `length`

    def line(self) -> str:
        if self.kind == "CTRL":
            def h(x: int | None, w: int) -> str:
                return "-" * w if x is None else f"{x:0{w}x}"
            wl = "-" if self.wLength is None else str(self.wLength)
            setup = (f"rt={h(self.bmRequestType, 2)} rq={h(self.bRequest, 2)} "
                     f"v={h(self.wValue, 4)} i={h(self.wIndex, 4)} l={wl:<5s}")
        else:
            setup = f"{'':38s}"
        n = len(self.data) // 2
        flags = ""
        if self.truncated:
            flags += f" TRUNC({n}/{self.length})"
        if self.status:
            flags += f" status={self.status}"
        return (f"{self.frame:6d} {self.t:10.6f} {self.kind:4s} ep{self.ep:02x} "
                f"{self.dir:3s} {setup} n={n:<6d} {self.data[:96]}"
                f"{'…' if len(self.data) > 96 else ''}{flags}")


# --------------------------------------------------------------------------
# Native pcapng reader (Linux usbmon link types)
# --------------------------------------------------------------------------

LINKTYPE_USB_LINUX = 189          # 48-byte usbmon header
LINKTYPE_USB_LINUX_MMAPPED = 220  # 64-byte usbmon header

BT_SHB, BT_IDB, BT_EPB, BT_SPB = 0x0A0D0D0A, 1, 6, 3


@dataclass
class UsbRecord:
    frame: int
    urb_id: int
    type: str           # 'S', 'C' or 'E'
    xfer: int           # 0 iso, 1 int, 2 ctrl, 3 bulk
    ep: int             # endpoint address incl. direction bit
    dev: int
    setup_present: bool
    ts: float
    status: int
    length: int         # urb length (S: requested, C: actual)
    setup: bytes        # raw 8-byte setup field
    data: bytes         # captured payload


def read_pcapng(path: str) -> Iterator[UsbRecord]:
    """Yield one UsbRecord per packet. Frame numbers count packets from 1, like tshark."""
    with open(path, "rb") as f:
        buf = f.read()
    pos, frame, endian = 0, 0, "<"
    hdr_len: dict[int, int] = {}       # interface id -> usbmon header length
    n_if = 0
    while pos + 12 <= len(buf):
        btype = struct.unpack_from(endian + "I", buf, pos)[0]
        if btype == BT_SHB:
            bom = buf[pos + 8:pos + 12]
            endian = "<" if bom == b"\x4d\x3c\x2b\x1a" else ">"
            hdr_len, n_if = {}, 0
        blen = struct.unpack_from(endian + "I", buf, pos + 4)[0]
        if blen < 12 or pos + blen > len(buf):
            break                       # truncated file
        body = buf[pos + 8:pos + blen - 4]
        if btype == BT_IDB:
            linktype = struct.unpack_from(endian + "H", body, 0)[0]
            hdr_len[n_if] = {LINKTYPE_USB_LINUX: 48, LINKTYPE_USB_LINUX_MMAPPED: 64}.get(linktype, 0)
            n_if += 1
        elif btype in (BT_EPB, BT_SPB):
            if btype == BT_EPB:
                if_id, _, _, caplen, _ = struct.unpack_from(endian + "IIIII", body, 0)
                pkt = body[20:20 + caplen]
            else:
                if_id = 0
                pkt = body[4:]
            frame += 1
            hl = hdr_len.get(if_id, 0)
            if hl and len(pkt) >= hl:
                yield _parse_usbmon(frame, pkt, hl)
        pos += blen


def _parse_usbmon(frame: int, pkt: bytes, hl: int) -> UsbRecord:
    # struct usbmon_packet (little endian, as written by Linux and VirtualBox)
    urb_id, typ, xfer, ep, dev, _bus, fsetup, _fdata = struct.unpack_from("<QBBBBHbb", pkt, 0)
    ts_sec, ts_usec, status, length, _len_cap = struct.unpack_from("<qiiII", pkt, 16)
    return UsbRecord(
        frame=frame, urb_id=urb_id, type=chr(typ), xfer=xfer, ep=ep, dev=dev,
        setup_present=(fsetup == 0), ts=ts_sec + ts_usec / 1e6, status=status,
        length=length, setup=pkt[40:48], data=pkt[hl:],
    )


def looks_like_vbox(recs: list[UsbRecord]) -> bool:
    """VirtualBox logs control setup stages as 8-byte submits whose wLength differs
    from the URB length; usbmon never does (its control submit length == wLength)."""
    ctrl_s = [r for r in recs if r.type == "S" and r.xfer == 2 and r.setup_present]
    if not ctrl_s:
        return False
    mismatch = sum(1 for r in ctrl_s if struct.unpack_from("<H", r.setup, 6)[0] != r.length)
    return mismatch > len(ctrl_s) // 4


def find_address_vbox(recs: list[UsbRecord], vid: int, pid: int) -> set[int]:
    """Find the device address by its device descriptor (returned in an IN data stage)."""
    needle = struct.pack("<HH", vid, pid)
    return {r.dev for r in recs
            if r.type == "C" and r.xfer == 2 and len(r.data) >= 12
            and r.data[0] == 18 and r.data[1] == 1 and r.data[8:12] == needle}


def pair_vbox(recs: list[UsbRecord], addrs: set[int]) -> list[Transfer]:
    """Reassemble VirtualBox stage records into whole transfers.

    Control: SETUP stage (S, 8 bytes) [+ DATA stage (S/C, wLength bytes)] + STATUS
    stage (S/C, 0 bytes), all under the same URB id. OUT data is taken from the data
    stage's setup field (max 8 bytes); IN data from the data stage's completion.
    Bulk/interrupt: one S and one C per URB, as in usbmon.
    """
    t0 = recs[0].ts if recs else 0.0
    result: list[Transfer] = []
    pending: dict[int, UsbRecord] = {}          # bulk/int submits by URB id
    ctrl: dict[int, dict] = {}                  # control state by device address
    for r in recs:
        if r.dev not in addrs or r.type == "E":
            continue
        if r.xfer != 2:
            if r.type == "S":
                pending[r.urb_id] = r
                continue
            s = pending.pop(r.urb_id, None)
            if s is None:
                continue
            is_in = bool(s.ep & 0x80)
            data = r.data if is_in else s.data
            actual = r.length if is_in else s.length
            result.append(Transfer(
                frame=s.frame, done_frame=r.frame, t=s.ts - t0,
                kind=XFER_NAMES.get(s.xfer, str(s.xfer)), ep=s.ep,
                dir="IN" if is_in else "OUT", status=r.status, data=data.hex(),
                length=actual, truncated=len(data) < actual))
            continue

        st = ctrl.get(r.dev)
        if r.type == "S":
            if st is None or st["stage"] == "done":
                # expect a SETUP stage: 8 bytes with a valid setup packet
                if r.length != 8 or not r.setup_present:
                    continue                    # stray status stage etc.; resync
                rt, rq, wv, wi, wl = struct.unpack("<BBHHH", r.setup)
                tr = Transfer(frame=r.frame, done_frame=r.frame, t=r.ts - t0, kind="CTRL",
                              ep=0x80 if rt & 0x80 else 0x00, dir="IN" if rt & 0x80 else "OUT",
                              bmRequestType=rt, bRequest=rq, wValue=wv, wIndex=wi, wLength=wl,
                              length=wl)
                ctrl[r.dev] = {"tr": tr, "stage": "data" if wl else "status"}
            elif st["stage"] == "data":
                tr = st["tr"]
                if tr.dir == "OUT":
                    got = r.setup[:min(r.length, 8)]
                    tr.data = got.hex()
                    tr.length = r.length
                    tr.truncated = len(got) < r.length
                st["stage"] = "data_c"
            elif st["stage"] == "status":
                st["stage"] = "status_c"
            continue

        # completion
        if st is None:
            continue
        tr = st["tr"]
        tr.done_frame = r.frame
        if r.status:
            tr.status = r.status
        if st["stage"] == "data_c":
            if tr.dir == "IN":
                tr.data = r.data.hex()
                tr.length = r.length
                tr.truncated = len(r.data) < r.length
            st["stage"] = "status"
        elif st["stage"] == "status_c":
            result.append(tr)
            st["stage"] = "done"
        # completion of the SETUP stage itself: nothing to do
    return result


# --------------------------------------------------------------------------
# usbmon captures via tshark
# --------------------------------------------------------------------------

FIELDS = [
    "frame.number", "frame.time_relative", "usb.urb_id", "usb.urb_type",
    "usb.transfer_type", "usb.endpoint_address", "usb.device_address",
    "usb.bmRequestType", "usb.setup.bRequest", "usb.setup.wValue",
    "usb.setup.wIndex", "usb.setup.wLength", "usb.urb_status", "usb.urb_len",
    "usb.data_len", "usb.capdata", "usb.data_fragment", "usb.control.Response",
    "usb.idVendor", "usb.idProduct",
]

XFER = {"0x00": "ISO", "0x01": "INT", "0x02": "CTRL", "0x03": "BULK"}


def _int(s: str) -> int | None:
    s = s.split(",")[0]
    if not s:
        return None
    return int(s, 0) if not s.lstrip("-").isdigit() else int(s)


def run_tshark(path: str) -> list[dict[str, str]]:
    cmd = ["tshark", "-r", path, "-T", "fields", "-E", "separator=\t", "-E", "occurrence=f"]
    for f in FIELDS:
        cmd += ["-e", f]
    out = subprocess.run(cmd, capture_output=True, text=True, check=True).stdout
    return [dict(zip(FIELDS, ln.split("\t"))) for ln in out.splitlines()]


def find_address(rows: list[dict[str, str]], vid: int, pid: int) -> set[int]:
    addrs = set()
    for r in rows:
        if r["usb.idVendor"] and _int(r["usb.idVendor"]) == vid and _int(r["usb.idProduct"]) == pid:
            addrs.add(int(r["usb.device_address"]))
    return addrs


def pair(rows: list[dict[str, str]], addrs: set[int]) -> list[Transfer]:
    pending: dict[str, dict[str, str]] = {}
    result: list[Transfer] = []
    for r in rows:
        if not r["usb.device_address"] or int(r["usb.device_address"]) not in addrs:
            continue
        urb, typ = r["usb.urb_id"], r["usb.urb_type"].strip("'")
        if typ == "S":
            pending[urb] = r
            continue
        s = pending.pop(urb, None)
        if s is None:
            continue
        ep = int(s["usb.endpoint_address"], 0)
        kind = XFER.get(s["usb.transfer_type"], s["usb.transfer_type"])
        if kind == "CTRL":
            rt = _int(s["usb.bmRequestType"]) or 0
            is_in = bool(rt & 0x80)
        else:
            is_in = bool(ep & 0x80)
        src = r if is_in else s
        data = (src["usb.capdata"] or src["usb.data_fragment"]
                or src["usb.control.Response"]).replace(":", "")
        actual = _int(src["usb.urb_len"])
        t = Transfer(
            frame=int(s["frame.number"]), done_frame=int(r["frame.number"]),
            t=float(s["frame.time_relative"]), kind=kind, ep=ep,
            dir="IN" if is_in else "OUT", status=_int(r["usb.urb_status"]), data=data,
            length=actual, truncated=actual is not None and len(data) // 2 < actual,
        )
        if kind == "CTRL":
            t.bmRequestType = _int(s["usb.bmRequestType"])
            t.bRequest = _int(s["usb.setup.bRequest"])
            t.wValue = _int(s["usb.setup.wValue"])
            t.wIndex = _int(s["usb.setup.wIndex"])
            t.wLength = _int(s["usb.setup.wLength"])
            if t.bmRequestType is None or not t.bmRequestType & 0x60:
                # standard request: tshark decodes its payload into descriptor fields,
                # not raw data, so a missing raw payload does not mean truncation
                t.truncated = False
        result.append(t)
    return result


# --------------------------------------------------------------------------

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("capture")
    ap.add_argument("--format", choices=["auto", "usbmon", "vbox"], default="auto",
                    help="capture format (default: detect)")
    ap.add_argument("--vid", default="07b3")
    ap.add_argument("--pid", default="143d")
    ap.add_argument("--addr", type=int, action="append", help="device address(es), overrides vid/pid lookup")
    ap.add_argument("--json", action="store_true", help="emit JSON lines instead of text")
    args = ap.parse_args()
    vid, pid = int(args.vid, 16), int(args.pid, 16)

    recs = list(read_pcapng(args.capture))
    fmt = args.format
    if fmt == "auto":
        fmt = "vbox" if looks_like_vbox(recs) else "usbmon"

    if fmt == "vbox":
        addrs = set(args.addr) if args.addr else find_address_vbox(recs, vid, pid)
        transfers = pair_vbox(recs, addrs) if addrs else []
    else:
        rows = run_tshark(args.capture)
        addrs = set(args.addr) if args.addr else find_address(rows, vid, pid)
        transfers = pair(rows, addrs) if addrs else []
    if not addrs:
        print("device not found in capture", file=sys.stderr)
        return 1
    ntr = sum(t.truncated for t in transfers)
    print(f"# {args.capture}: format {fmt}, device address(es) {sorted(addrs)}, "
          f"{len(transfers)} transfers, {ntr} with truncated payload", file=sys.stderr)
    for t in transfers:
        print(json.dumps(asdict(t)) if args.json else t.line())
    return 0


if __name__ == "__main__":
    sys.exit(main())
