# 20261129_scan_300_colour_6x4_vbox.pcapng

- Action: VM started (scanner auto-attached by USB filter), one colour scan of the 6x4" photo at
  300 dpi, VM shut down. Windows output of the same scan: `20261129_scan_300_colour_6x4_vbox.jpg`
  (1196x1752 px).
- Recorded by the **VirtualBox USB sniffer** on xHCI root hub LUN#1 (LUN#0 stayed empty), not
  usbmon. Complete bulk payloads (no 245 760-byte truncation). ~30 k packets, 84.8 s, 20.4 MB.
- Format quirk: VirtualBox logs control transfers as separate setup/data/status stages under the
  same URB id; an OUT data stage's payload is stored in the 8-byte setup field, so control OUT data
  > 8 bytes is lost (14 transfers here: the register-table writes, flagged TRUNC by decode.py).
  Control IN and bulk data are complete. Decode with `analysis/decode.py` (auto-detects vbox).
- Cross-check: the scan part matches the usbmon capture `20261129_scan_300_colour_6x4.pcapng`
  99 % transfer-by-transfer (differences: last image block length, extra writes at the end).
- Device address inside the VM: 2.
- Image: 17 105 400 bytes = 2236 lines x 7650 bytes. See docs/PROTOCOL.md section 7.1.
