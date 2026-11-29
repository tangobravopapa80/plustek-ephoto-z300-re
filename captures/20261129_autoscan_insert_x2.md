# 20261129_autoscan_insert_x2.pcapng

- Action: VM running, ePhoto open (300 dpi colour, post-processing off). Capture started ~2 s
  before inserting the photo; the scanner pulled it in and scanned automatically; waited 10 s.
  Repeated once, then waited a further 7 s. No button press.
- Background: with the VM shut down (no driver), inserting a photo does nothing; the feed is
  started by the Windows driver (manual test, 2026-11-29).
- usbmon, device address 11, 35.9 s, 5357 transfers. Two full 300 dpi scans (scan 1: t=3.9-8.0,
  scan 2: t=21.8-26.0). Image reads truncated (usbmon limit).
- The VirtualBox sniffer recorded the same session (renamed after VM shutdown, if kept).
- Findings: docs/PROTOCOL.md section 8a.
