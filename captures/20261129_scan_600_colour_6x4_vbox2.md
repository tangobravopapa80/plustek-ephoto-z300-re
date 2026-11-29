# 20261129_scan_600_colour_6x4_vbox2.pcapng

- The **same scan** as `20261129_scan_600_colour_6x4.pcapng` (usbmon), recorded at the same time by
  the VirtualBox USB sniffer (xHCI LUN#1). ePhoto post-processing OFF. Windows output:
  `20261129_scan_600_colour_6x4.jpg` (5100x4541, full frame).
- VM session from start to shutdown; device address 2 inside the VM; 23 267 transfers.
- Complete image data: 134 x 520 192 + 134 x 8 + 229 376 + 124 = 69 936 300 bytes = 4571 lines.
  Byte-identical to the usbmon capture up to its 245 760-byte truncation (all 135 blocks).
- 26 control OUT transfers > 8 bytes are truncated (VirtualBox limitation); use the usbmon capture
  for control traffic.
- Findings: docs/PROTOCOL.md sections 7, 7.5.
