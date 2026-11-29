# 20261129_scan_600_colour_6x4_vbox.pcapng

- Action: VM started (scanner auto-attached), one colour scan of the same 6x4" photo at 600 dpi,
  fed the same way as the 300 dpi scan; VM shut down. Windows output of the same scan:
  `20261129_scan_600_colour_6x4_vbox.jpg` (2390x3503 px, 600 dpi).
- Recorded by the VirtualBox USB sniffer on xHCI LUN#1 (file renamed from vmcapture_lun1.pcapng).
  74.5 MB, complete bulk payloads. Control-transfer quirks as in `*_300_*_vbox.md`.
- Image: 69 936 300 bytes = 4571 lines x 15 300 bytes (5100 px RGB). Colour line offset 12 lines.
- Findings: docs/PROTOCOL.md sections 7.2, 7.3.
