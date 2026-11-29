# Plan: first 600 dpi hardware run of the prototype

Status: approved by Torben 2026-11-29. Full per-transfer listing: `hardware_run_600_plan.txt`
(regenerate with `python3 -m proto.scan --plan --dpi 600`).

Same method, same deviations and same unknown requests as the approved and successful 300 dpi
runs (`hardware_run_300.md`): replay of usbmon captures in original order, byte-identical payloads,
never faster than the original timeline; flash requests (and the ready polls of dropped writes)
dropped; polling loops replaced by "read until the vendor's last value" (a wait for 0x100 = 0x33
also accepts 0xF3, PROTOCOL.md 8a); cleanup = vendor stop + idle restore on error or Ctrl-C.
Verified offline: `python3 -m proto.scan --sim --dpi 600` sends 23 (init) + 247 (scan) OUT
transfers identical to the captures and assembles a 5100 × 4547 image.

| Segment | Source | Steps | OUT transfers |
|---|---|---|---|
| init | `20261129_plugin_init.pcapng` 6607–9600 (as for 300 dpi) | 365 | 23 |
| wait for paper | reg 0x101 bit 0x08 (as for 300 dpi) | – | 0 |
| scan | `20261129_scan_600_colour_6x4.pcapng` 2553–9243 | 1515 | 247 |
| cleanup (only on error/Ctrl-C) | same capture, 7767–9243 | 53 | 23 |

## Differences from the 300 dpi run
- The scan registers of section 7.4 (PROTOCOL.md) take their 600 dpi values; shading upload
  61 952 + 512 bytes; image read in 134 blocks of 520 192 bytes (+ tails).
- **The motor runs much longer and slower**: under Windows the scan took 15.5 s from start to the
  end of the photo (300 dpi: 1.6 s), and the motor was stopped 4.4 s after that (300 dpi: 0.5 s)
  while the buffered data was read. A total of about 22 s from paper detection to idle.
- OUT request kinds are the same as at 300 dpi (v=0082, 0083, 008B, 008C, 008D); only the number
  of bulk headers differs (142 vs. 74).

## Known limitation (as before)
Fixed replay: use the same photo, inserted the same way as in the 600 dpi capture. A length
mismatch most likely ends in a timeout → cleanup; the photo may have to be pulled out by hand.

## Command
`python3 -m proto.scan --hardware --dpi 600 --out runs/scan_600.png --raw-out runs/scan_600.raw --log runs/<date>_scan600.log`

## Preconditions
VM shut down, scanner on, udev rule installed (all as for the 300 dpi runs).

## Run log
- 2026-11-29, run 1: **success.** Paper detected, all 270 bulk IN transfers (69 936 300 bytes),
  0x100 30 → 33 → F3 → F1 with 15.5 s from 33 to F3 (Windows 15.55 s), stop and idle restore,
  interface released, no warnings. Image `runs/scan_600.png` (5100 × 4547).
  Compared with the Windows output of the same photo (`captures/20261129_scan_600_colour_6x4.jpg`,
  a different pass, registered by shift dy=-8, dx=74): mean RGB 109.1/102.4/93.4 vs. Windows
  109.0/103.1/93.8 (no colour cast), column high-pass std (streak indicator) 1.23/1.31/1.33 vs.
  Windows 1.24/1.41/1.43 (no extra streaks), green correlation 0.977. Remaining pixel difference
  (mean 9–10 counts) is consistent with the different pass (sub-pixel shift, slight skew) and JPEG.
  Log: `runs/20261129_scan600.log`.
