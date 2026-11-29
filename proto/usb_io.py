"""USB transport for the Z300 prototype.

* UsbTransport  - the real scanner via pyusb (needs approval before use, CLAUDE.md).
* SimTransport  - answers from a recorded capture; also checks that every OUT transfer is
                  byte-identical to the recorded one. Used to test the prototype offline.

Every transfer is logged at DEBUG level in a format comparable with analysis/decode.py.
"""
from __future__ import annotations

import logging

from . import commands as C

log = logging.getLogger("z300.usb")

CTRL_TIMEOUT_MS = 2000
BULK_TIMEOUT_MS = 10000


def _log_ctrl(direction: str, req: C.Request, data: bytes) -> None:
    log.debug("CTRL %-3s rt=%02x rq=%02x v=%04x i=%04x l=%-5d n=%-6d %s", direction,
              req.bmRequestType, req.bRequest, req.wValue, req.wIndex, req.wLength,
              len(data), data[:48].hex())


class Transport:
    def ctrl_out(self, req: C.Request, data: bytes) -> None: raise NotImplementedError
    def ctrl_in(self, req: C.Request) -> bytes: raise NotImplementedError
    def bulk_out(self, data: bytes) -> None: raise NotImplementedError
    def bulk_in(self, length: int) -> bytes: raise NotImplementedError
    def close(self) -> None: pass

    def read_register(self, reg: int) -> int:
        """PROTOCOL.md 3.1"""
        reply = self.ctrl_in(C.read_register_request(reg))
        if len(reply) != 2 or reply[1] != C.READ_REGISTER_MARKER:
            raise IOError(f"bad register read reply for 0x{reg:03x}: {reply.hex()}")
        return reply[0]


class UsbTransport(Transport):
    def __init__(self) -> None:
        import usb.core
        import usb.util
        self._usb = usb
        dev = usb.core.find(idVendor=C.USB_VID, idProduct=C.USB_PID)
        if dev is None:
            raise IOError("scanner 07b3:143d not found (is it attached to the VM?)")
        if dev.is_kernel_driver_active(C.USB_INTERFACE):
            raise IOError("interface is claimed by another driver (VirtualBox?)")
        dev.set_configuration()
        usb.util.claim_interface(dev, C.USB_INTERFACE)
        self.dev = dev
        log.info("opened scanner on bus %d address %d", dev.bus, dev.address)

    def ctrl_out(self, req: C.Request, data: bytes) -> None:
        _log_ctrl("OUT", req, data)
        n = self.dev.ctrl_transfer(req.bmRequestType, req.bRequest, req.wValue, req.wIndex,
                                   data, timeout=CTRL_TIMEOUT_MS)
        if n != len(data):
            raise IOError(f"short control write {n}/{len(data)}")

    def ctrl_in(self, req: C.Request) -> bytes:
        data = bytes(self.dev.ctrl_transfer(req.bmRequestType, req.bRequest, req.wValue,
                                            req.wIndex, req.wLength, timeout=CTRL_TIMEOUT_MS))
        _log_ctrl("IN", req, data)
        return data

    def bulk_out(self, data: bytes) -> None:
        log.debug("BULK OUT ep%02x n=%-6d %s", C.EP_BULK_OUT, len(data), data[:48].hex())
        n = self.dev.write(C.EP_BULK_OUT, data, timeout=BULK_TIMEOUT_MS)
        if n != len(data):
            raise IOError(f"short bulk write {n}/{len(data)}")

    def bulk_in(self, length: int) -> bytes:
        data = bytes(self.dev.read(C.EP_BULK_IN, length, timeout=BULK_TIMEOUT_MS))
        log.debug("BULK IN  ep%02x n=%-6d %s", C.EP_BULK_IN, len(data), data[:48].hex())
        return data

    def close(self) -> None:
        try:
            self._usb.util.release_interface(self.dev, C.USB_INTERFACE)
        finally:
            self._usb.util.dispose_resources(self.dev)
            log.info("released scanner")


class SimTransport(Transport):
    """Plays the device side of a recorded transfer list (analysis/decode.py Transfers)."""

    def __init__(self, recorded: list) -> None:
        self.rec = recorded
        self.pos = 0
        self.sent_out = 0

    def _next(self, kind: str, direction: str, req: C.Request | None):
        for i in range(self.pos, len(self.rec)):
            t = self.rec[i]
            if t.kind != kind or t.dir != direction:
                continue
            if req is not None and (t.bmRequestType, t.bRequest, t.wValue, t.wIndex) != \
                    (req.bmRequestType, req.bRequest, req.wValue, req.wIndex):
                continue
            self.pos = i + 1
            return t
        raise IOError(f"simulation: no recorded {kind} {direction} {req} after index {self.pos}")

    def ctrl_out(self, req: C.Request, data: bytes) -> None:
        _log_ctrl("OUT", req, data)
        t = self._next("CTRL", "OUT", req)
        if bytes.fromhex(t.data) != data:
            raise IOError(f"simulation: OUT payload differs from frame {t.frame}")
        self.sent_out += 1

    def ctrl_in(self, req: C.Request) -> bytes:
        data = bytes.fromhex(self._next("CTRL", "IN", req).data)
        _log_ctrl("IN", req, data)
        return data

    def bulk_out(self, data: bytes) -> None:
        t = self._next("BULK", "OUT", None)
        if bytes.fromhex(t.data) != data:
            raise IOError(f"simulation: bulk OUT payload differs from frame {t.frame}")
        self.sent_out += 1

    def bulk_in(self, length: int) -> bytes:
        t = self._next("BULK", "IN", None)
        data = bytes.fromhex(t.data)
        actual = t.length if t.length is not None else len(data)
        if actual > length:
            raise IOError(f"simulation: frame {t.frame} delivered {actual} > requested {length}")
        return data + bytes(actual - len(data))      # usbmon-truncated data padded with 0
