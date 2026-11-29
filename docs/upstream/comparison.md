# Cross-check: bosstschopp-star/plustek-ephoto-z300 vs. Windows USB captures of a second unit

Upstream: https://github.com/bosstschopp-star/plustek-ephoto-z300 (commit `23846c4`, 2026-11-07),
read on 2026-11-29. Nothing from that repository was run.

Our evidence comes from a **second Z300** (07b3:143d, bcdDevice 7.02), driven by the Windows driver
**V6.8.0.1** in a VirtualBox VM and recorded with usbmon on the Linux host (control traffic complete)
and with the VirtualBox USB sniffer (bulk data complete). Frame numbers below refer to our captures:

| Tag | Capture | Content |
|---|---|---|
| I | `20261129_plugin_init.pcapng` | driver init on attach, idle polling |
| A | `20261129_autoscan_insert_x2.pcapng` | two automatic 300 dpi colour scans (ePhoto post-processing off) |
| S | `20261129_scan_300_colour_6x4.pcapng` | 300 dpi colour scan (post-processing on) |
| S6 | `20261129_scan_600_colour_6x4.pcapng` | 600 dpi colour scan (post-processing off), with the Windows output image |

All scans are of the same 6×4" photo. We also replayed these sequences with our own pyusb prototype
and got complete 300 and 600 dpi scans on Linux (`docs/PROTOCOL.md` 8b).

"Upstream" means their `docs/PROTOCOL.md` / code; section numbers are theirs.

---

## A. Confirmed on a second unit

| Upstream claim | Our evidence |
|---|---|
| Register read `wValue 0x8E\|(reg&0x100)`, `wIndex (reg<<8)\|0x22`, reply `[val, 0x55]`; batched writes `wValue 0x83` with reg/val pairs (§3) | I, e.g. frames 6643–6659 (init table), 6753 (read 0x01) |
| Windows uses `bRequest 0x04`, `0x0C` for status (§7) | all captures |
| Paper sensor = `0x101` bit `0x08`, active low; feed is host-initiated (§4b) | A frames 199, 5545 (D8→D0, driver reacts ~30 ms later); with no driver attached a photo is not pulled in; our Linux prototype saw the same transition |
| SPI flash access `8B/07`, `8B/09`, `8A/10` (JEDEC `c8 40 13`), `8B/0B` addr, `8A/0F` 64-byte reads (§4a) | I frames 6685–6701; Windows reads bank 2 (0x20000, 32 KiB) before a 300 dpi scan and bank 3 (0x30000, 64 KiB) before a 600 dpi scan |
| Shading flash header: `u16[6]` = dpi, `u32@0x14` = pixels·3, `u32@0x18` = pixels (§4a) | ours: 300 dpi → 300 / 7650 / 2550, 600 dpi → 600 / 15300 / 5100 |
| **Shading upload = flash data copied unchanged in blocks of 504 bytes + 8 filler bytes** (§10) | **61/61 blocks (300 dpi, A) and 122/122 blocks (600 dpi, S6) byte-identical** to the flash data read in the same session; filler always `00`×8 |
| Bulk header `wValue 0x82`, 8 bytes addr+len; first image block `wIndex 8`, then `0`; writes `wIndex 1` (§4f, §7) | A, S, S6 |
| Image block 34 lines (260 100 / 520 200 bytes) (§9) | A, S6 |
| Slope table 300 dpi: 25641, …, plateau 1500 (§7) | A frame 2373 ff. (256 × u16) |
| Channel offset R −6 / B +6 lines at 300 dpi, ∓12 at 600 dpi (§8, §9) | best cross-correlation shift on our raw scans; matches `LINESPACE = -24` at HWDPI 1200 |
| Columns mirrored (`HorizontalMirror = 1`) (§8) | Windows output = raw mirrored left-right (S6 vs. its JPEG) |
| **Line jitter with period 4** (README) | present at **600 dpi** on our unit, in our Linux raw scan *and* in the Windows output with post-processing off (spectral peak of the line-to-line difference at f = 1/4: ≈ 16 700 × the median); **not** measurable at 300 dpi (≈ 4×) |

## B. New findings / differences (candidates for issues)

### B1. AFE gain/offset come from the flash header, not from a fixed sequence
The first six `u16` of the shading flash header are written to the AFE right before the shading
upload, in every scan we have (A×2, S, S6):

| flash header word | 0 | 1 | 2 | 3 | 4 | 5 |
|---|---|---|---|---|---|---|
| AFE register (via `51`/`5D`/`5E`) | 5 | 6 | 7 | 2 | 3 | 4 |
| our unit, 300 dpi | 0x10A | 0x10A | 0x10E | 0x28 | 0x10 | 0x0B |
| our unit, 600 dpi | 0x109 | 0x108 | 0x10C | 0x22 | 0x06 | 0x00 |

(A frames 2271–2291; S6 corresponding frames.) Upstream's `ep_sequence.h` contains the values of the
upstream unit (300 dpi: 0x104/0x106/0x108, 0x2E/0x1A/0x14; 600 dpi: 0x103/0x106/0x104,
0x29/0x12/0x0B) — so on any other unit the driver combines that unit's own shading with another
unit's AFE settings. Suggestion: write AFE 5/6/7/2/3/4 from flash header words 0–5, like Windows.
(Their own header should contain exactly their hard-coded values — easy to verify.)

### B2. How Windows ends the readout (no use of the paper sensor)
- During the image readout Windows reads `0x100` once before every block except the first, but
  **never reads `0x101`** (only before the first block and after the stop). So Windows does not use
  the paper sensor to end the scan.
- When `0x100` first shows `F3` (bits `0xC0`, "end of document"), Windows reads
  `0x10B..0x10D` (upstream's `SCANCNT`) once and then reads exactly **SCANCNT + 500 lines at 300 dpi /
  + 1000 at 600 dpi** (= 2000 at 1200 dpi). Last header = remaining bytes. Stop (`02=40`,
  `25..27=00`) within 20 ms of the last block.

| Scan | SCANCNT at F3 | lines read in total | difference |
|---|---|---|---|
| A scan 1 (300) | 1770 | 2270 | 500 |
| A scan 2 (300) | 1801 | 2301 | 500 |
| S (300) | 1738 | 2238 | 500 |
| S6 (600) | 3571 | 4571 | 1000 |

Our prototype implements this rule; in simulation against all four scans it produces the same
length and byte-identical OUT transfers as Windows. Upstream stops 930 lines (`SheetfedLoadPaperStep`)
after `0x101` bit `0x08` sets. We cannot check from Windows traffic when that bit sets during a scan
(Windows does not read it) — question for upstream: at which line does it clear on your unit, and
how does that compare with SCANCNT at F3?

### B3. 600 dpi motor table: Windows V6.8.0.1 uses 22 000, upstream uses 11 000
In S6 Windows uploads to 0x10000000/4000/8000: `38461`, then `22000` × 255 (300 dpi: 25641 … 1500).
Upstream uses `38461, 11000` (from a vendor register log). The 6" photo took 15.5 s from `0F=01` to
F3 at 600 dpi (1.56 s at 300 dpi), and our replayed 600 dpi scan matches the Windows output
geometrically (green correlation 0.977 after registration). Possibly the step mode or driver version
differs; worth comparing.
Hypothesis linking B3 and the jitter: at 600 dpi `LPERIOD` = 5500 and the step time 22 000 → one
motor step every 4 lines = period 4; at 300 dpi 1500 vs. 3000 → two steps per line, no jitter.

### B4. Tone curve of the Windows driver without ePhoto post-processing
ePhoto applies `AutoDeskew`, `PhotoEnhance`, `RemoveStreak` and an ICC profile by default
(`Pref.ini` `[Photo]`, `[ICCProfile] ApplyICC=1`). With all four off, the Windows output of S6 is
raw → channel alignment → mirror → per-channel curve (no crop; the last 6 aligned lines are
dropped). Measured curve (median Windows value per raw value):

| raw | 5 | 10 | 20 | 40 | 80 | 120 | 160 | 200 | 240 |
|---|---|---|---|---|---|---|---|---|---|
| R | 12 | 41 | 75 | 115 | 161 | 194 | 215 | 236 | 247 |
| G | 14 | 46 | 78 | 115 | 160 | 190 | 212 | 232 | 249 |
| B | 6 | 35 | 68 | 103 | 154 | 182 | 210 | 230 | 247 |
| upstream `en_curve_y` | 47.5 | 55.1 | 73.6 | 113.2 | 158.7 | 188.2 | 211.8 | 230.4 | 245.2 |

Mid-tones and highlights agree within ~3 counts; upstream lifts black to ~40 (raw 0 → 39.9),
Windows keeps it near 0. If upstream's reference was taken with ePhoto's defaults, `PhotoEnhance`/ICC
may explain the difference. The gamma tables uploaded by Windows (0x01000000/0200/0400) are the
identity (255, 511, …, 65535), so the curve is applied in software.

### B5. Smaller points
- The ready poll `IN 0C/8E/0020` returns `0x55` after a write and `0xAA` when polled again without a
  new write (seen on our unit with the prototype).
- Before the first image block Windows reads `0x102..0x105` (upstream `VALIDWORD`) once
  (A 2269, S 2557, S6 1203; meaning unclear) and does not check `0x100`.
- `0x8B/07 01` is sent by Windows in every init, also without a following flash read.

## C. Results of running the upstream backend on our unit (2026-11-29)
See `docs/plans/upstream_driver_test.md`. Runs A (unmodified) and B (own AFE values) at 300 dpi:
- The backend works on our unit (second device).
- **B1 confirmed with a measurement:** A clips 14.1 % of the photo's pixels at 255; B and the Windows
  replay 0.01 %; B matches Windows within 0.7 % at all percentiles.
- B2: `0x101` bit `0x08` sets at line 1768 during the scan (close to SCANCNT at F3, 1738–1801); the
  upstream rule then reads 930 instead of 500 lines — harmless, trimmed afterwards.

## D. Not checked (yet)
- Segment gaps (zero byte pairs at period 126 bytes, 300 dpi) — not looked for in our data.
- Chip identity (CGL126): no new evidence from our side.
