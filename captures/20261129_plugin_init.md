# 20261129_plugin_init.pcapng

- Action: Windows VM (VirtualBox) already running; capture started on host `usbmon1`, then the
  scanner was attached to the VM; Windows driver V6.8.0.1 loaded. No scan, no paper.
- Scanner: device address 16 on bus 1 (re-enumerated during attach, frames 4447–4657).
- Duration 470.5 s, ~23 k packets (capture kept running after init). Init/flash read
  frames 6607–9587 (t = 153.6–155.1 s); idle polling from then until the end (frame 23357).
- Contents: register init table, AFE setup, full register read-back (0x01–0x120),
  SPI flash ID + 64 KiB flash read, then ~5 min of idle polling (regs 0x32/0x101 every 110 ms, 0x33 every 5 s). Control transfers only, no bulk data.
- Noise: device 10 (17ef:608d) interrupt traffic; ignore.
- Decode: `python3 analysis/decode.py captures/20261129_plugin_init.pcapng`
- Findings: see docs/PROTOCOL.md sections 1–6.
