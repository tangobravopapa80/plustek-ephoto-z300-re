# Plustek ePhoto Z300 (07b3:143d) – USB protocol

Single source of truth for protocol findings. Every claim cites its evidence and is marked
**confirmed** (seen directly in a capture/descriptor) or **hypothesis** (inferred).
Frame numbers refer to the *submit* frame as printed by `analysis/decode.py`.

Captures referenced:
- `I` = `captures/20261129_plugin_init.pcapng` (scanner attached to running Windows VM, driver
  V6.8.0.1 loads, no scan). Device address 16.

## 1. Device and transport

- One vendor interface; bulk IN 0x81, bulk OUT 0x02, interrupt IN 0x83 (1 byte). **confirmed**
  (`lsusb -v`, 2026-11-29).
- During plug-in init **only control transfers on EP0 are used**; no bulk traffic at all.
  **confirmed** (I, all of frames 6607–14801).
- The driver submits one interrupt-IN URB on 0x83 that is later cancelled (status -2, ENOENT).
  **confirmed** (I, 6619). Purpose (button event, per vendor model file key
  `ButtonEventFromInterrupt=1`) **hypothesis**.
- Vendor control requests use `bmRequestType` 0x40 (OUT) / 0xC0 (IN), `bRequest` 0x04 or 0x0C.
  **confirmed** (I).

## 2. Chipset

- Genesys Logic ASIC. **confirmed** by the vendor driver containing Genesys ASIC classes
  (`CGL846`, `CGL843Ex`, `CGL125`, `CGL126`, `CGL128`) and by the request layout below, which
  matches what the sane `genesys` backend uses for its GL124/GL846/GL847 family.
- Register space extends beyond 0xFF (registers 0x100–0x120 are read). **confirmed**
  (I, register dump starting at 6753). In sane `genesys`, only the GL124 has registers above 0xFF;
  GL846/GL847 do not. → The Z300 is a **GL12x part (GL124 successor: GL125/126/128)**.
  **hypothesis** (strong). The exact part number has not been seen yet.

## 3. Register access

### 3.1 Read one register
`IN  rt=C0 rq=04 wValue=0x008E (reg < 0x100) or 0x018E (reg >= 0x100) wIndex=(reg & 0xFF) << 8 | 0x22 wLength=2`
→ reply `[value, 0x55]`. The second byte is always 0x55. **confirmed** (I, e.g. 6753 reads
reg 0x01 = 0x22; 6613 reads reg 0x101 = 0x48).

### 3.2 Write registers (batched)
`OUT rt=40 rq=04 wValue=0x0083 wIndex=0 data = reg0,val0, reg1,val1, ...` (up to 64 bytes =
32 pairs per transfer). **confirmed** (I, 6643/6651/6655/6659 write the init table;
6673 = single write reg 0x0B = 0x64).

The init table written at 6643–6659 is identical to key `"0"` in the vendor model file
`ScanInfoVID_07B3_PID_143D.plist` (01=22, 02=78, 03=20, 04=02, …). **confirmed** (byte compare
of the first transfer).

### 3.3 Ready/status poll
`IN rt=C0 rq=0C wValue=0x008E wIndex=0x0020 wLength=1` → `0x55`. Sent after every write.
**confirmed** (I, 6611, 6649, …; 26 occurrences, always 0x55). Meaning ("ack/ready")
**hypothesis**.
On the real scanner, the same poll sent a second time without a write in between answered
**0xAA**: after `OUT rq=0C v=008B i=0007 01` the poll gave 0x55, the next poll (the vendor had
written `v=008B i=0009` in between, which the prototype drops) gave 0xAA. **confirmed**
(prototype run `runs/20261129_stage1.log`, 2026-11-29). So the poll acknowledges the preceding
write (0x55) and answers 0xAA when there is nothing new to acknowledge. **hypothesis** (strong).

### 3.4 Other EP0 requests seen once (meaning unknown, **hypothesis** only)
| Frame | Request | Data |
|---|---|---|
| 6607 | IN  rq=0C v=008A i=26FE l=1 | → 01 |
| 6609 | OUT rq=0C v=008B i=26FE l=1 | 00 |
| 6663 | OUT rq=0C v=008C i=0010 l=1 | 0D |
| 6669 | OUT rq=0C v=008C i=0013 l=1 | 0D |
| 6685 | OUT rq=0C v=008B i=0007 l=1 | 01 |

## 4. Analog front end (AFE)

AFE registers are written indirectly through ASIC registers: 0x51 = AFE address,
0x5D/0x5E = data (high/low byte). Each AFE write is one 6-byte batched register write
`51 aa 5D hh 5E ll`. **confirmed** (I, 6717–6747 write AFE regs 0–7 with 0x0068, 0x0080, 0, 0, …).
Matches vendor model file keys `AfeWriteReg=0x0051,0x005d,0x005e` and `AfeReadReg=0x0050,0x0107,0x0108`.

## 5. SPI flash (calibration store) – READ ONLY

The vendor driver stores shading calibration in an on-board SPI flash
(model file: `FlashRAM=1`, `SaveShadingToFlash=1`, `flash_addr_sheetfed_300/600`).

- `IN rq=04 v=008A i=0010 l=3` returns `C8 40 13`. **confirmed** (I, 6695). That is a JEDEC ID:
  GigaDevice (0xC8) GD25Q40-class, 4 Mbit / 512 KiB. **hypothesis**.
- `IN rq=04 v=008A i=000F l=64` repeated 1025 times = 65 600 bytes read, which matches the
  64 KiB `flash_addr_sheetfed_600` region. **confirmed** count (I, from 6701 on); 546 blocks are all
  0xFF, the rest hold data (stored shading). Interpretation **hypothesis**.
- `OUT rq=04 v=008B i=0009/000B l=4` with data 00000000 precede the reads; probably set the flash
  address. **hypothesis**.
- **No flash erase/program was observed in this capture**, but the exact write opcodes are not
  known yet. Our driver must never send `v=008B` / `v=008C` requests that are not byte-identical to
  observed read-path traffic, and must never replay a capture section in which calibration is saved.

- After the flash read has started, one more `OUT rq=04 v=008B i=000B` with data `00 00 02 00`
  is sent. **confirmed** (I, 7391, t=154.04). Possibly a new flash address/bank; compare with
  `flash_addr_sheetfed_300 = "2,0x00000,0x08000"`. **hypothesis**.
- The flash reads run from 6701 to 9587 (t = 153.78–155.05 s). **confirmed** (I).

## 6. Idle behaviour (after init)

Full capture I: 470 s, vendor traffic until the end of the capture (frame 23357).
After init (from t ≈ 155 s) the driver sends **only register reads**, no writes. **confirmed** (I).

| Register | Interval | Values seen | Notes |
|---|---|---|---|
| 0x32 | 110 ms (median) | always `FE` | 2833 reads; init wrote `02`, so read-back ≠ written value → input bits |
| 0x101 | 110 ms, read right after 0x32 | `48` once before AFE init, then `D8` | 2837 reads |
| 0x33 | 5.0 s | `1E` (`16` once) | 65 reads |

All three intervals **confirmed** (I). Interpretation, all **hypothesis**:
- 0x32 holds GPIO inputs (paper sensor and/or the button: model file `DetectPaperSensor`,
  `BUTTONS=1`, `PollingButtonEvent=0`). 0x101 is a status register (in sane `gl124` the
  registers ≥ 0x100 include status). A capture where paper is inserted and removed while idle,
  and one where the button is pressed, will show which bit moves.
- 0x33: model file key `StandbyReg = 0x33,0x08`. Once, right after init, the driver writes
  `33=16` then `33=1E`, i.e. toggles bit 0x08. **confirmed** (I, 7377, 7383). Read-back matches
  what was written, so the 5 s read is a standby/lamp-state check, not an input. Relation to
  `StandbyOffTime=5` (minutes?) **hypothesis**.

## 7. Bulk transfers (memory read/write via AHB address)

Capture `S` = `captures/20261129_scan_300_colour_6x4.pcapng` (one 6x4" colour scan, 300 dpi,
scanner already attached). **Bulk IN payloads are missing from S** (usbmon data flag `D`,
transfer flag `URB_DMA_SG_COMBINED`: the host IOMMU merged the scatter-gather list, so usbmon
cannot copy the data). Bulk OUT payloads and all lengths are present.

Every bulk transfer is announced with a control OUT:
`OUT rt=40 rq=04 wValue=0x0082 wIndex=<i> wLength=8`, data = `addr (u32 LE), length (u32 LE)`,
followed by the bulk transfer on EP 0x02 (write) or EP 0x81 (read). **confirmed** (S):
- image reads: header `00 00 00 10  04 F8 03 00` = addr 0x10000000, len 0x0003F804 = 260 100,
  served as one 260 096-byte bulk IN plus one 4-byte bulk IN (3063–3819, 65×);
  last read `B8 44 03 00` = 214 200 = 214 016 + 184 (3821). Lengths match exactly.
- `wIndex` = 0x0008 for the first image read, 0x0000 for the rest; 0x0001 for writes. Meaning
  **hypothesis**.
Same scheme as the sane `genesys` backend uses for GL124-class chips (AHB address + length).

Writes observed before the scan (S), all **confirmed** as transfers. (Correction 2026-11-29: an
earlier version of this table had the gamma and motor tables swapped.)
The shading upload's bulk OUT is padded to whole 512-byte packets (31 232 sent for len 31 080).
| Frame | Header (addr, len) | Bulk OUT | Likely content |
|---|---|---|---|
| 2295 | 0x10014000, 0x7968 | 30 720 + 512 B | shading data (read from flash just before, 1247–) |
| 2373/2381/2389 | 0x10000000 / 0x10004000 / 0x10008000, 0x200 | 512 B each, identical | **motor acceleration tables** (256 × u16 LE, falling: 300 dpi 25641 → 1500; 600 dpi 38461 then constant 22000). **confirmed** values (S, V6b); meaning **hypothesis** (strong) |
| 2409/2417/2425 | 0x01000000 / 0x01000200 / 0x01000400, 0x200 | 512 B each | **gamma tables R/G/B**, 256 × u16 LE = 255, 511, … 65535 = identity at both resolutions → the ASIC outputs linear data. **confirmed** values (S, V6b); meaning **hypothesis** (strong) |

Total image data read in S: 17 120 700 bytes, in 2.0 s (t = 12.16–14.16). **confirmed**.

### 7.1 Image data format (300 dpi colour)
Capture `V` = `captures/20261129_scan_300_colour_6x4_vbox.pcapng` (VirtualBox USB sniffer, xHCI
LUN#1; complete bulk payloads), with its own Windows output `…_vbox.jpg` (1196 × 1752 px) from the
same scan. (S, taken with usbmon, has each bulk IN truncated to 245 760 bytes.)
- The image is the concatenation of all bulk IN data on EP 0x81 in order, including the short
  tail transfers (4 or 184/244 bytes). **confirmed** (V: 65 × 260 096 + 65 × 4 + 198 656 + 244
  = 17 105 400 bytes).
- 8-bit RGB, pixel-interleaved (R,G,B per pixel), 2550 px = 7650 bytes per line (8.5" at 300 dpi).
  V: 2236 lines, S: 2238 lines (length depends on the photo feed). Total = lines × 7650 exactly.
  **confirmed** (V and S).
- The whole 8.5"-wide feed path is delivered; the photo sits on a near-black background
  (mean RGB ≈ 1.0/1.2/1.6) and must be cropped in software. V: photo bbox x 738–1953, y 236–2011
  = 1216 × 1776 px vs. Windows 1196 × 1752 (Windows crops ~10 px more per side). **confirmed**.
- **Horizontal mirror**: the Windows output equals the raw image mirrored left-right. **confirmed**
  (V vs. its JPEG, same scan). Matches model file `HorizontalMirror=1`.
- Raw values are linear; the Windows output ≈ raw^(1/2.1) per channel (fitted gamma R 2.11,
  G 2.18, B 1.86) plus cropping. **confirmed** as a fit; the exact vendor curve is unknown.
- No column streaks in the background (column std < 0.5 counts), so shading correction is applied
  inside the ASIC with the uploaded shading data. **hypothesis** (strong).

### 7.2 Image data format (600 dpi colour)
Capture `V6` = `captures/20261129_scan_600_colour_6x4_vbox.pcapng` (VirtualBox sniffer, complete),
Windows output of the same scan `…_600_colour_6x4_vbox.jpg` (2390 × 3503 px, 600 dpi).
- Read blocks: 134 × (520 192 + 8) bytes + 229 376 + 124 (bulk IN sizes, V6). Block size is exactly
  twice the 300 dpi block (260 096 + 4). **confirmed**.
- 8-bit RGB, pixel-interleaved, 5100 px = 15 300 bytes per line (8.5" at 600 dpi), 4571 lines;
  69 936 300 = 4571 × 15 300 exactly. **confirmed** (V6).
- Shading upload is 61 952 bytes (300 dpi: 30 720). **confirmed** (V6 bulk OUT sizes).
- Same left-right mirror and near-black background as 300 dpi. **confirmed** (visual, V6).

### 7.3 Colour line offset (both resolutions)
The three colour channels of one raw line do not show the same document line. Relative to G,
R shows the document line k lines *earlier in the feed* and B k lines *later*, i.e. to align:
`R_out[y] = R_raw[y+2k], G_out[y] = G_raw[y+k], B_out[y] = B_raw[y]`.
- k = 6 at 300 dpi, k = 12 at 600 dpi. **confirmed** (V and V6: best cross-correlation
  R/B vs. G at dy = ∓k, dx = 0; correlation 0.97–0.99). After correction the colour fringes at
  edges disappear and the 600 dpi detail matches the Windows output visually.
- This equals model file `LINESPACE = -24` at `HWDPI = 1200` scaled to the scan resolution
  (24 × dpi / 1200). **hypothesis** for other resolutions.
- Each output image loses 2k lines (bottom/top) to the alignment.

### 7.4 Registers that differ between 300 and 600 dpi
Captures `S` (300 dpi) and `S6` = `captures/20261129_scan_600_colour_6x4.pcapng` (600 dpi, usbmon,
complete control traffic). Register values in effect when `0F=01` (start scan) is written,
obtained by applying all register writes in order. All differences **confirmed** (S vs. S6); the
"reading" column is a **hypothesis** to be checked against sane `gl124`.

| Reg | 300 | 600 | Reading |
|---|---|---|---|
| 0x0B | 4C | 8C | |
| 0x16 | 23 | 33 | |
| 0x18 | 01 | 00 | |
| 0x1D | 00 | 03 | |
| 0x26–0x27 | 2A 3D | 54 79 | with 0x25 (=00): 24-bit value 10 813 → 21 625 (≈ ×2): line count? |
| 0x29–0x2B | 2B B5 F0 | 2C F4 8F | |
| 0x5E | 0B | 00 | AFE data register: residue of the last AFE write, not a scan parameter |
| 0x72–0x73 | 08 09 | 07 08 | |
| 0x7E–0x7F | 0B B8 | 15 7C | 16-bit 3000 → 5500: motor speed? (model file `Motor/Curve = 20,3000,250`) |
| 0x84 | 7D | D7 | |
| 0x86–0x87 | 0A 73 | 14 C3 | 16-bit 2675 → 5315 (≈ ×2) |
| 0xA5, 0xAB | 17, 17 | 02, 02 | |

Bulk headers at 600 dpi (S6), **confirmed**: shading upload `addr 0x10014000, len 0xF2D8` (62 168;
300 dpi: 0x7968 = 31 080) with a 61 952 + 512-byte bulk OUT; gamma and motor-table uploads identical
to 300 dpi; image reads `len 0x0007F008` = 520 192 + 8 (134×) and a last read `0x0003807C`.

### 7.5 Windows output without post-processing
With ePhoto's `AutoDeskew`, `PhotoEnhance`, `RemoveStreak` and `ApplyICC` off, the Windows output
of S6 is the full feed width, 5100 × 4541 px (raw: 5100 × 4571), i.e. no cropping. **confirmed**
(`captures/20261129_scan_600_colour_6x4.jpg`). The cropping seen at 300 dpi came from
`AutoDeskew`, not from the driver.

The same scan was recorded by usbmon (S6) and the VirtualBox sniffer (V6b =
`captures/20261129_scan_600_colour_6x4_vbox2.pcapng`): all 135 image blocks are byte-identical
up to the usbmon truncation point. **confirmed**.

Windows output = raw → colour alignment (k = 12, 7.3) → left-right mirror → first 4541 of the
4547 aligned lines (the last 6 are dropped) → per-channel tone curve. Offset dy = 0, dx = 0.
**confirmed** (V6b vs. its JPEG, best correlation at (0,0)).
Measured tone curve raw → Windows (median per raw value), **confirmed** as a measurement:

| raw | 5 | 10 | 20 | 40 | 80 | 120 | 160 | 200 | 240 |
|---|---|---|---|---|---|---|---|---|---|
| R | 12 | 41 | 75 | 115 | 161 | 194 | 215 | 236 | 247 |
| G | 14 | 46 | 78 | 115 | 160 | 190 | 212 | 232 | 249 |
| B | 6 | 35 | 68 | 103 | 154 | 182 | 210 | 230 | 247 |

Since the ASIC gamma tables are identity (section 7), this curve is applied by the Windows
software. It is close to, but not exactly, a 2.2 gamma (it has a black-point offset).

Tool: `python3 analysis/extract_image.py <capture> --dpi 600 --align --mirror --out x.png`
reproduces the geometry steps (verified identical to the manual pipeline on V6b).

## 8. Scan sequence (S, outline)

All **confirmed** as traffic in S; the interpretations in brackets are **hypothesis**.
1. t=10.86 reg 0x101 changes D8→D0 (paper detected?), 0x33 written (standby off?).
2. 535–547: full register table rewritten with scan values; AFE regs 0–7 rewritten (551–579).
3. 1179–1239: regs 0xD0–0xF8 written (motor/timing tables?).
4. 1243–: `v=008B i=000B 00000200` then 512× 64-byte flash reads = 32 KiB
   (= `flash_addr_sheetfed_300` length 0x8000) [stored 300 dpi shading].
5. 2271–2291: AFE offset/gain written (AFE regs 2–7).
6. 2295–2431: bulk writes (shading, gamma, motor tables, section 7).
7. 2397–2405: scan geometry registers; 2433: `01=23`; 3013: **`0F=01` [start scan]**.
8. 3063–3827: 66 image reads; reg 0x100 read between them (`F3`).
9. 3885: `02=40`, 3889: `25..27=0` [stop/eject]; reg 0x100 polled until it changes F3→F1;
   5351 `OUT rq=0C v=008D i=0000 00`; 5357–5443: idle register table and AFE restored.
- Reg 0x32 bit 0x02 is clear (`FC`) from t=11.97 to 14.76, i.e. during the paper pass
  [paper sensor]. **Withdrawn**, see section 8a.
- **The feed is host-initiated.** With the scanner powered and connected but not attached to any
  driver (VM shut down), inserting a photo does nothing; with the Windows driver running, the
  photo is pulled in and scanned automatically. **confirmed** (manual test by Torben, 2026-11-29).
  Consistent with S: the driver starts the scan setup ~30 ms after reg 0x101 changes D8→D0
  (t=10.86 → 10.89). So the driver polls the paper sensor and starts the scan itself; the scanner
  firmware does not move paper on its own. Our driver therefore controls every motor movement.

## 8a. Paper sensor and scan trigger

Capture `A` = `captures/20261129_autoscan_insert_x2.pcapng` (usbmon, 300 dpi colour, ePhoto
post-processing off): photo inserted twice (≈2 s and ≈20 s after capture start), each time pulled
in and scanned automatically. Both scans show the same sequence. Times are (scan 1 / scan 2).

| Event | Scan 1 | Scan 2 | Status |
|---|---|---|---|
| reg 0x101 D8 → D0 (bit 0x08 cleared) | 3.91 | 21.83 | **confirmed** in both |
| driver reacts (first write, scan setup starts) | 3.94 | 21.86 | ~30 ms later, **confirmed** |
| `0F=01` (start scan) | 5.29 | 23.24 | **confirmed** |
| reg 0x100 30 → 33 (bits 0x03 set) | 5.35 | 23.30 | **confirmed** |
| reg 0x100 33 → F3 (bits 0xC0 set) | 6.91 | 24.88 | 1.62 / 1.64 s after start, **confirmed** |
| `02=40`, `25..27=00` (stop) | 7.41 | 25.43 | 0.50 / 0.55 s after F3, **confirmed** |
| reg 0x100 F3 → F1 | 7.42 | 25.43 | **confirmed** |
| idle register table restored, reg 0x101 → DC → D8 | 7.93–7.99 | 25.95–25.99 | **confirmed** |

Interpretation (all **hypothesis**):
- **Confirmed on Linux with the prototype** (`runs/20261129_stage1_run2.log`, 2026-11-29): after
  the replayed init, reg 0x101 read D8 until the photo was inserted, then D0. Init + idle reads of
  0x32/0x101 returned the same values as under Windows (FE / D8).
- **Reg 0x101 bit 0x08 = paper at the entry sensor, active low** (1 = no paper, 0 = paper). It is
  the only bit that changes before the driver reacts, in both scans and in S (t=10.86). This is
  the scan trigger: the driver polls 0x101 every 110 ms and starts the scan when bit 0x08 clears.
  It is set again only after the scan has finished and the paper has left.
- Reg 0x100 is the scan-status register: 0x03 set while the scan runs; 0xC0 set ~1.6 s after start
  (for this 6" photo at 300 dpi), most likely "end of document seen" (trailing edge passed the
  sensor); the driver then stops the motor about 0.5 s later. Bit 0x02 clears after the stop.
- On Linux (prototype stage 2, `runs/20261129_stage2.log`) reg 0x100 went 30 → 33 → F3 with
  1.54 s from 33 to F3 (Windows: 1.56 / 1.58 s): the end-of-document moment is set by the paper,
  not by the host. **confirmed**. The vendor driver keeps reading image blocks after F3 (13 of 66
  blocks in scan 1 of A); before each block it checks 0x100 for 0x33 or F3. **confirmed** (A).
- Reg 0x101 further changes during a scan (D0→D4→C4→C5→A5, then DC) follow the scan steps; their
  meaning is **open**.
- **Reg 0x32 bit 0x02 is not a reliable paper signal**: it cleared at 5.11–7.99 in scan 1 but at
  22.03–23.05 in scan 2 (before the scan even started). The earlier hypothesis (section 8) is
  withdrawn. Meaning **open**.
- No button press was recorded in A.

## 8c. Image length and end of the image readout

Captures A (scan 1, 300 dpi), S (300 dpi) and S6 (600 dpi). All rows **confirmed**:

| Scan | lines delivered when 0x100 first reads F3 | reg 0x10B–0x10D (24-bit BE) | total lines delivered | total − reg |
|---|---|---|---|---|
| A scan 1, 300 dpi | 1734 | 1770 (frame 3421) | 2270 | 500 |
| S, 300 dpi | 1734 | 1738 (frame 3355) | 2238 | 500 |
| S6, 600 dpi | 3570 | 3571 (frame 7433) | 4571 | 1000 |

- **Confirmed on hardware with the prototype's event-driven readout** (2026-11-29,
  `docs/plans/hardware_run_event_driven.md`): 300 dpi 6" (SCANCNT 1806 → 2306 lines), 300 dpi 4"
  (1194 → 1694) and 600 dpi 4" (2347 → 3347); each photo complete, measured 4.00–4.02 × 5.94".
- The vendor driver reads 0x10B, 0x10C, 0x10D once, directly after it first sees 0x100 = F3
  (end of document). **confirmed**. The value is the number of lines scanned up to the end of
  the document; the driver then reads exactly **500 more lines at 300 dpi, 1000 at 600 dpi**
  (= 2000 at 1200 dpi, 1.67", presumably the distance from the paper sensor to the CIS line).
  **confirmed** for the three scans; the scaling with dpi and the physical reason are **hypothesis**.
- Image blocks have a fixed size of 34 lines (300 dpi: 260 100 bytes; 600 dpi: 520 200 bytes);
  the last header carries the remaining bytes (A: 198 900 = 26 lines; S: 214 200 = 28 lines;
  S6: 229 500 = 15 lines). **confirmed**.
- Each block is read as one bulk IN of the length rounded down to 512 bytes plus one bulk IN of
  the remainder (260 100 = 260 096 + 4; 198 900 = 198 656 + 244). **confirmed**.
- The first image header uses wIndex 0x0008 (S, A) and the following ones 0x0000. **confirmed**.
- Before the first header the driver reads 0x102–0x105 and does not check 0x100; before every
  later header it reads 0x100 once (0x33 or F3). **confirmed** (A frames 2801–2809, 3555–3557).
- The stop (`02=40`, `25..27=00`) follows within 20 ms of the last block (A: 7.39 → 7.41 s;
  S6: 43.41 → 43.43 s). **confirmed**. The "0.5 s / 4.4 s after F3" in 8a is just the time needed
  to read the remaining lines.
- During the readout the driver also reads reg 0x006 (always 0x18) and 0x101 occasionally, and
  0x102–0x105 once before the first block (A 2269, S 2557, S6 1203; meaning **open**).

## 8b. Milestone: replayed scan on Linux

2026-11-29: the prototype (`proto/`) produced a complete 300 dpi colour scan on Linux by replaying
the vendor's init and scan sequences (flash access dropped, calibration data replayed from the
capture), with the processing of 7.1–7.5. **confirmed** (`docs/plans/hardware_run_300.md`,
`runs/20261129_stage2_run2.log`). This confirms the image format, colour offset, mirroring and that
replayed shading data gives a streak-free image.
Same day, 600 dpi: complete scan on Linux, compared with the Windows output of the same photo:
no colour cast (mean RGB within 0.7 counts), no extra streaks (column high-pass std equal or
lower). **confirmed** (`docs/plans/hardware_run_600.md`).

## 8d. Findings from the cross-check with the upstream driver (2026-11-29)

Details and evidence: `docs/upstream/comparison.md`.
- **Shading upload = flash data unchanged, 504 bytes + 8 zero bytes per 512-byte block.**
  **confirmed** (61/61 blocks in A at 300 dpi, 122/122 in S6 at 600 dpi). Flash bank 2 (0x20000)
  for 300 dpi, bank 3 (0x30000) for 600 dpi; 32-byte header.
- **Flash header words 0–5 are the AFE calibration**: Windows writes them to AFE registers
  5, 6, 7, 2, 3, 4 right before the shading upload. **confirmed** (A×2, S, S6). Our unit:
  300 dpi 0x10A/0x10A/0x10E/0x28/0x10/0x0B, 600 dpi 0x109/0x108/0x10C/0x22/0x06/0x00.
- **During the readout Windows never reads 0x101**; the end is decided via 0x100 and SCANCNT (8c).
  **confirmed**.
- **Period-4 line jitter at 600 dpi**, in our raw data and in the Windows output (post-processing
  off); not at 300 dpi. **confirmed** (spectral test). Cause: one motor step (22 000) per 4 line
  periods (5500)? **hypothesis**.

## 8e. Status LED (yellow / blue) (2026-12-24)

Evidence: Torben watching the LED during `runs/20261224_led_step_a.log` and
`runs/20261224_led_step_b2.log` (approved hardware tests, app closed, no paper).
- After power-on the LED is **yellow**; it turns **blue** once a driver has initialised the
  scanner (Windows: when the software is opened; upstream backend: at the first scan, and it stays
  blue afterwards). **confirmed** (observed by Torben on both systems).
- Power-on state reads `0x101 = 48`, `0x32 = F1`, `0x34`/`0x35`/`0x36 = 00`. **confirmed** (B2 log).
- Writing **`0x32 = 02` alone** in the power-on state does **not** turn the LED blue; `0x32` still
  reads `F1`. **confirmed** (A log, rerun at 00:30:24).
- Writing the init's GPIO block **`31=00 32=02 33=0C 34=80 35=0F 36=0C 37=00 38=C0`** (same values
  and order as the register init table, one single-register write each) turns the LED **constant
  blue**. Afterwards `0x34..0x36` hold the written values and `0x32` reads `F2` (bit 0x02 set);
  `0x101` stays `48`. **confirmed** (B2 log, 00:31:33).
- Interpretation: `0x32` bit 0x02 drives the ready LED (model file `LedReadyID = "10,1"`, GPIO10),
  but only once `0x34..0x36` enable the GPIO outputs; they are zero after power-on. **hypothesis**
  (matches the GPIO layout of the related Genesys chips; not tested register by register).
- A scan after only the GPIO block was written works normally (the backend rewrites the whole
  table at scan start). **confirmed** (Torben, scan with ePhoto Scan right after B2).
- The upstream app on the fork (`app/paper.py`) now writes this block once per connected scanner
  if `0x101` reads `48`: LED blue within ~2 s of opening the app, and again after a power-adapter
  replug with the app open; scanning works afterwards. **confirmed** (Torben, 2026-12-24).
- Unplugging only the USB cable leaves the LED blue: the LED and register state are powered by the
  adapter, so the LED means "initialised", not "connected". **confirmed** (observed by Torben).

## 9. Open questions
- Exact ASIC (GL124/125/126/128); the upstream driver argues for CGL126 (`docs/upstream/comparison.md`): look for a chip-ID register or compare register map with
  sane `gl124.cpp`.
- Remaining bits of 0x32/0x100/0x101 (see 8a); button: needs a capture with a button press.
- Which of `0x34..0x36` enables the LED output, and what the `0x31`/`0x33`/`0x37` changes in 8e mean.
- Register differences 300 vs 600 dpi: needs control-transfer support for VirtualBox captures in
  `decode.py`, or a usbmon capture of the 600 dpi scan (control part is complete there).
