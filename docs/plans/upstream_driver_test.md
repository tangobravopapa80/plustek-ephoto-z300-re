# Plan: test the upstream SANE backend on Torben's scanner (step 2)

Status: approved by Torben 2026-11-29.

Upstream: https://github.com/bosstschopp-star/plustek-ephoto-z300, commit `23846c4` (2026-11-07),
cloned to the scratchpad. Only `sane/` is built; nothing is installed system-wide.

## Why
Decide whether draft issue 1 (`docs/upstream/issues/01-afe-from-flash-header.md`) has real value:
does using another unit's AFE gain/offset make a measurable difference on this scanner? Side
results: does the upstream driver work on a second unit, and at which line does its paper-sensor
stop trigger (question in draft issue 2)?

## What is run
Two builds of `sane/ephoto.c`, each used for **one 300 dpi colour scan** of the same 6×4" photo,
with `--enhance=no` (linear data, comparable with our raw data) and `EPHOTO_DUMP_RAW` (untrimmed raw
image) and `EPHOTO_DEBUG=1` (their step log):

| Run | Build | Difference |
|---|---|---|
| A | unmodified upstream | AFE 5/6/7/2/3/4 = 0x104, 0x106, 0x108, 0x2E, 0x1A, 0x14 (upstream unit) |
| B | A with 6 bytes changed in `ep_payload` (300 dpi sequence, offset 691) | AFE = 0x10A, 0x10A, 0x10E, 0x28, 0x10, 0x0B (this unit's flash header = what Windows sends) |

Patch for B (bytes of the six AFE writes, `51 aa 5d hh 5e ll`): `ll` 04→0A, 06→0A, 08→0E, 2E→28,
1A→10, 14→0B. Nothing else changes.

Command (per run; built library in a local folder, SANE pointed at it, no install):
```
EPHOTO_DEBUG=1 EPHOTO_DUMP_RAW=runs/upstream_A_raw.ppm \
SANE_CONFIG_DIR=<local dir with dll.conf = "ephoto"> LD_LIBRARY_PATH=<local build dir> \
scanimage -d ephoto:ephoto:z300 --resolution 300 --enhance=no --format=png -o runs/upstream_A.png
```
Recommended: record each run with usbmon (`sudo tshark -i usbmon1 -w - > captures/<date>_upstream_A.pcapng`)
so we know exactly what was sent.

## How it differs from what we have already sent to the scanner (risk review)
From reading `sane/ephoto.c` and `ephoto_sequence.h`:

1. **Flash read before every scan**, with the same requests Windows uses: SPI enable `8B/07 01`,
   `8B/09 00000000`, address `8B/0B` = 0x00020020 (Windows: 0x00020000), then 64-byte reads `8A/0F`.
   The backend contains **no flash erase or program code**. Their notes say the device hangs if the
   flash is read without the enable step; their code always sends it.
2. **Fast-move slope tables** (`38461, 11000`) are written to `0x1000C000` and `0x10010000` before the
   scan. Windows did not write these slots in any of our recordings — new for this unit.
3. Register sequence = their recording of a Windows A4 scan on their unit (300 dpi), including
   their AFE values (run A). Same request types as Windows (`bRequest 0x04`, `0x0C` for `8C`).
4. **Stop:** reads up to the A4 length (4171 lines) but stops 930 lines after `0x101` bit `0x08` sets;
   if that bit never sets, the motor runs for the full A4 length (~4 s at 300 dpi) — harmless.
5. **End:** if the paper has left, the eject is skipped (`02` written without the motor bit); then it
   waits up to 6 s for the motor to stop and otherwise switches it off (`02=00`, `02=78`).
6. **No cleanup on Ctrl-C** inside a scan (the scan runs inside `sane_start`). **Do not press Ctrl-C**;
   in an emergency switch the scanner off with its power button.
7. The photo must be inserted **before** starting `scanimage` (it returns "no documents" otherwise).
   It will not be pulled in until the scan starts.

Electrical/mechanical risk is low: the values are in the normal operating range and the sequence
comes from a working Windows scan on the same model. The main residual risks are a hung device
(→ power cycle) and a paper that has to be pulled out by hand.

## Evaluation (offline, after the runs)
- Raw dumps A and B, and our earlier Windows-equivalent replay `runs/scan_300.raw`: channel
  alignment, registration of the photo area, per-channel mean and ratio.
- **Decision rule for issue 1:** if A differs from B (and B ≈ our replay) by **> 2 %** in any
  channel mean or in colour balance → submit issue 1 with the measured numbers instead of "I would
  expect". If **< 1 %** → drop issue 1 (or mention it only as a remark). In between → discuss.
- From the debug log of A: the line where "paper sensor clear" was logged vs. the length rule of
  draft issue 2.

## Preconditions
- Build dependencies, once: `sudo apt install libusb-1.0-0-dev libsane-dev` (Torben, in a terminal).
- VM shut down; scanner on; udev rule in place (already done).
- The same photo, inserted the same way as before.

## Run log
- 2026-11-29: approved by Torben (runs A and B); build dependencies installed.
- 2026-11-29 22:13, run A attempt 1: sane_start returned "out of documents" (0x101 bit 0x08 set at start); only the status read was sent. Log: runs/upstream_A_attempt1.log.
- 2026-11-29 22:13:44, run A: **success**. Status at start 0xD0 (paper present after pushing the photo to the rollers). Read 2720 lines (43 blocks skipped); "paper sensor clear at line 1768" (0x101 bit 0x08), stop 930 lines later; eject off, motor stopped by itself, status 0xD8. Output runs/upstream_A.png (2550 x 1806, trimmed), raw runs/upstream_A_raw.ppm, log runs/upstream_A.log, capture captures/20261129_upstream_A.pcapng (incl. attempt 1).
- 2026-11-29 22:15:03, run B: **success**, identical behaviour to A (sensor clear at line 1768, stop
  2720, eject off, motor stopped by itself). Output runs/upstream_B.png, raw runs/upstream_B_raw.ppm,
  log runs/upstream_B.log, capture captures/20261129_upstream_B.pcapng.
- **Evaluation:** photo pixels clipped at 255: A 14.1 %, B 0.01 %, Windows replay (runs/scan_300.raw)
  0.01 %. Percentiles p10..p99 per channel: B = Windows within 0.7 %; A 9-18 % brighter in mid-tones /
  highlights, ~10 % darker at p10. Visual check: in A face, hands, shirt and part of the wall are
  blown out. **Decision rule met (> 2 %): issue 1 has real value**; draft updated with the numbers.
- Paper-sensor question (issue 2): 0x101 bit 0x08 sets at line 1768 during the scan, close to
  Windows' SCANCNT at end-of-document (1738-1801); the upstream rule then reads 930 lines instead of
  500 — only a longer run-out, trimmed afterwards. **Issue 2 has little value.**
