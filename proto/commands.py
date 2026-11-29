"""Named USB requests, registers and bits of the Plustek ePhoto Z300 (Genesys GL12x ASIC).

Every constant points to the section of docs/PROTOCOL.md where it is documented.
Register *values* are not hard-coded here: the prototype replays the values observed in
captures (see segments.toml), so only the request layout and the registers the replay
logic itself has to understand are named.
"""
from __future__ import annotations

from dataclasses import dataclass

USB_VID = 0x07B3                    # PROTOCOL.md 1
USB_PID = 0x143D                    # PROTOCOL.md 1
USB_INTERFACE = 0                   # PROTOCOL.md 1: one vendor interface
EP_BULK_IN = 0x81                   # PROTOCOL.md 1
EP_BULK_OUT = 0x02                  # PROTOCOL.md 1
EP_INTERRUPT_IN = 0x83              # PROTOCOL.md 1 (not used by the prototype)

# bmRequestType / bRequest (PROTOCOL.md 1, 3)
RT_VENDOR_OUT = 0x40
RT_VENDOR_IN = 0xC0
RQ_BUFFER = 0x04
RQ_REGISTER = 0x0C

# wValue codes (PROTOCOL.md 3, 5, 7)
VAL_BULK_HEADER = 0x0082            # 7: 8-byte "addr, len" header before every bulk transfer
VAL_WRITE_REGISTERS = 0x0083        # 3.2: batched reg,val pairs
VAL_FLASH_READ = 0x008A             # 5: with RQ_BUFFER, wIndex 0x0F (data) / 0x10 (JEDEC id)
VAL_FLASH_ADDRESS = 0x008B          # 5: with RQ_BUFFER, wIndex 0x09 / 0x0B: sets the flash address
VAL_READ_REGISTER = 0x008E          # 3.1: reg < 0x100; +0x0100 for reg >= 0x100
VAL_READ_REGISTER_HIGH = 0x018E     # 3.1
READ_REGISTER_INDEX_LOW = 0x22      # 3.1: wIndex = reg << 8 | 0x22
READ_REGISTER_MARKER = 0x55         # 3.1: second reply byte of a register read

# Ready / status polls on RQ_REGISTER (PROTOCOL.md 3.3, 8)
VAL_STATUS = 0x008E
IDX_READY = 0x0020                  # 3.3: reply 0x55 after every register write
REPLY_READY = 0x55
IDX_BULK_DONE = 0x0018              # 7/8: polled after each bulk OUT, reply 0x02

# Bulk header wIndex values (PROTOCOL.md 7, 8c)
IDX_IMAGE_READ_FIRST = 0x0008       # 8c: first image block of a scan
IDX_IMAGE_READ = 0x0000             # 8c: following image blocks
HEADER_FORMAT = "<II"               # 7: address, length (little endian)

# Flash access the prototype must never send (CLAUDE.md hardware rules, PROTOCOL.md 5).
FLASH_INDEXES_READ = {0x000F, 0x0010}
FLASH_INDEXES_ADDRESS = {0x0009, 0x000B}

# Registers the replay logic reads (PROTOCOL.md 6, 8a)
REG_SCAN_STATUS = 0x100             # 8a: 0x03 while scanning, 0xC0 end of document
SCAN_STATUS_RUNNING = 0x33          # 8a: value the vendor waits for before each image block read
SCAN_STATUS_DOC_END = 0xC0          # 8a: set once the trailing edge has passed; data still follows
REG_IO_STATUS = 0x101               # 8a: bit 0x08 = paper at entry sensor, active low
REG_DOC_END_LINES = 0x10B           # 8c: 0x10B..0x10D, 24-bit big endian: lines scanned at doc end
DOC_END_LINES_BYTES = 3             # 8c
EXTRA_LINES_AFTER_DOC_END_1200 = 2000   # 8c: 500 lines at 300 dpi, 1000 at 600 dpi
REG_LINE_COUNT = 0x25               # 7.4: 0x25..0x27, 24-bit big endian, programmed line count
LINE_COUNT_BYTES = 3                # 7.4
PAPER_PRESENT_MASK = 0x08           # 8a: 0 = paper present
IDLE_POLL_INTERVAL_S = 0.110        # 6: vendor polls 0x32/0x101 every 110 ms


@dataclass(frozen=True)
class Request:
    """One control request as it appears on the wire."""
    bmRequestType: int
    bRequest: int
    wValue: int
    wIndex: int
    wLength: int

    @property
    def is_in(self) -> bool:
        return bool(self.bmRequestType & 0x80)


def read_register_request(reg: int) -> Request:
    """PROTOCOL.md 3.1"""
    value = VAL_READ_REGISTER_HIGH if reg >= 0x100 else VAL_READ_REGISTER
    return Request(RT_VENDOR_IN, RQ_BUFFER, value, (reg & 0xFF) << 8 | READ_REGISTER_INDEX_LOW, 2)


def register_of(req: Request) -> int | None:
    """Register number if `req` is a single-register read (PROTOCOL.md 3.1), else None."""
    if req.bmRequestType == RT_VENDOR_IN and req.bRequest == RQ_BUFFER \
            and req.wValue in (VAL_READ_REGISTER, VAL_READ_REGISTER_HIGH) \
            and req.wIndex & 0xFF == READ_REGISTER_INDEX_LOW:
        return (0x100 if req.wValue == VAL_READ_REGISTER_HIGH else 0) | (req.wIndex >> 8)
    return None


def is_flash_access(req: Request) -> bool:
    """Requests that read the SPI flash or set its address (PROTOCOL.md 5). Never sent."""
    if req.bRequest != RQ_BUFFER:
        return False
    if req.wValue == VAL_FLASH_READ and req.wIndex in FLASH_INDEXES_READ:
        return True
    return req.wValue == VAL_FLASH_ADDRESS and req.wIndex in FLASH_INDEXES_ADDRESS


def poll_satisfied(reg: int, until: int, value: int) -> bool:
    """Whether a register poll may continue (PROTOCOL.md 8a).

    Normally the exact value the vendor driver waited for. Exception: a wait for "scan running"
    on the scan status register is also satisfied once the end-of-document bits are set,
    because the vendor driver keeps reading image blocks after that (PROTOCOL.md 8a, run 2).
    """
    if value == until:
        return True
    return (reg == REG_SCAN_STATUS and until == SCAN_STATUS_RUNNING
            and value & SCAN_STATUS_RUNNING == SCAN_STATUS_RUNNING
            and value & SCAN_STATUS_DOC_END == SCAN_STATUS_DOC_END)
