# Test plan: AFE values from the flash header (upstream backend, local build)

**Status:** done 2026-12-03 — **passed** (attempt 3).

## What changed
Local build `build/upstream-ephoto`, commit `3455dbb` (branch `z300-local`): the backend reads the
AFE gain/offset from the scanner's own shading flash header instead of using one unit's
recorded values (upstream issue #5, `docs/upstream/comparison.md` B1).

## The only change in USB traffic compared with run B (`upstream_driver_test.md`)
- The flash read address is the bank start `0x20000` instead of `0x20020` (request `8B`/`0B`), and
  the read is 32 bytes longer (30 632 instead of 30 600 bytes, still in 64-byte `8A`/`0F` reads).
  The Windows driver reads the bank from `0x20000` (`captures/20261129_scan_300_colour_6x4.pcapng`),
  so this is an observed sequence. **Read only; nothing is written to flash.**
- The AFE writes (`51`/`5D`/`5E`, registers 5,6,7,2,3,4) get the values from the header. Offline
  test with this unit's headers from the Windows captures: the resulting sequence is byte-identical
  to the one used in run B at 300 and 600 dpi. So the register writes are exactly those of run B.
- Everything else (motor, stop rule, eject handling) is unchanged from runs A/B.

## What is run
`bash build/afe_test/run.sh` from the repo root:
1. Checks that no VirtualBox VM is running and that the scanner is on USB.
2. `SANE_DEBUG_DLL=4 scanimage -L` with `SANE_CONFIG_DIR`/`LD_LIBRARY_PATH` pointing at
   `build/afe_test/` and stops unless SANE loaded the test build from there. The installed backend in
   `/usr/lib` is not touched.
3. One scan, 300 dpi, `--enhance=no`, `EPHOTO_DEBUG=1`, `EPHOTO_DUMP_RAW` →
   `runs/afe_flash_300.png`, `.raw.ppm`, `.log`.

Same precautions as runs A/B: insert the photo before starting; **do not press Ctrl-C during the
scan** (the backend has no cleanup inside a scan); if something goes wrong, switch the scanner off.

## Pass criteria
- The log contains `AFE from flash: 5=0x10a 6=0x10a 7=0x10e 2=0x028 3=0x010 4=0x00b`.
- The scan behaves like run B (sensor clear, stop ~930 lines later, motor stops by itself).
- `python3 -I build/afe_test/compare.py runs/upstream_B_raw.ppm runs/afe_flash_300.raw.ppm`:
  clipping ≈ 0 % like B (A had 4.6 % by this measure) and percentiles close to B
  (the photo may sit a little differently, so small differences are expected).

If it passes: push `3455dbb` to the private repo `plustek-ephoto-z300-local`, then (optional)
install with `sudo bash install.sh` and remove `/etc/sane.d/dll.d/ephoto`.

## Results
- 2026-12-03 08:52:15, attempt 1: `sane_start` returned "out of documents" (paper sensor did not see
  the photo); only the status read was sent. SANE loaded the test build from `build/afe_test/lib`
  (checked in `runs/afe_flash_300.list.log`). Log: `runs/afe_flash_300_attempt1.log`.
- 2026-12-03 08:52:41, attempt 2: **stale library**: `build/afe_test/lib` held a build from before the
  `afe_patch` fix (the source was fixed and tested offline, but the library was not rebuilt), so the log
  says "AFE: registers not found in the sequence, using the recorded values" and the scan used
  upstream's AFE values. Scan otherwise normal: status 0xD0 at start, sensor clear at line 1156, stop
  at 2108, eject off, motor stopped by itself, status 0xD8. A different photo than runs A/B (landscape,
  sensor clear at 1156 instead of 1768), so it is not comparable with them.
  **What it does confirm on hardware:** the flash read from the bank start returns a valid header
  (the message is only reached after `afe_from_header` accepted it), and the shading data still lines
  up after the 32-byte offset change (image without colour bands). Files: `runs/afe_flash_300_attempt2_stale.*`.
  It also serves as the "built-in values" reference for this photo.
  Fix: library rebuilt and copied; `run.sh` now refuses to run if the library is older than the source
  or differs from the build.
- 2026-12-03 08:54:13, attempt 3 (rebuilt library, same photo as attempt 2): **passed.**
  Log: `AFE from flash: 5=0x10a 6=0x10a 7=0x10e 2=0x028 3=0x010 4=0x00b` (= this unit's header
  values from the Windows captures). Status 0xD0 at start, sensor clear at line 1156, stop at 2108,
  eject off, motor stopped by itself, status 0xD8 (identical to attempt 2).
  `compare.py` attempt 2 (built-in values) vs attempt 3 (flash values), same photo, 1211 photo rows each:
  clipped at 255: 0.88 % → 0.00 %; percentiles p75–p99 14–19 % lower, the same pattern as run A → B
  on 2026-11-29. Visually: highlights (truck, stone pedestal) keep detail, no colour bands.
  Files: `runs/afe_flash_300.*`.
- 600 dpi with flash values: not run (600 dpi with this backend is untested on this unit). The offline
  test gives the same register bytes as the hand-edited 600 dpi sequence.

## Follow-up: 600 dpi (requested by Torben 2026-12-03)
**First run of the upstream backend at 600 dpi on this unit.** `bash build/afe_test/run.sh 600`
(same build `3455dbb`, same checks), statue photo, `--enhance=no`, output `runs/afe_flash_600.*`.

What is new compared with everything run so far on this unit:
- Upstream's 600 dpi sequence (`ep_seq600`) with its motor table `38461, 11000 × 255`. The Windows
  driver uploads `38461, 22000 × 255` at 600 dpi (comparison B3) and our replay with 22000 gave the
  correct geometry. 11000 µs per step is still 7× slower than the 300 dpi plateau (1500), so it is
  not a mechanical risk, but **the image may come out half as tall** as it should on this unit.
- Flash bank 3 (`0x30000`, 32 + 61 200 bytes, read only); AFE values expected
  `5=0x109 6=0x108 7=0x10c 2=0x022 3=0x006 4=0x000`.
- Stop rule: 1860 lines after the paper sensor clears; if the photo is still at the sensor at the end,
  the eject runs at 11000 µs/step and `settle()` switches the motor off after 6 s (the photo may
  then still be in the slot — pull it out by hand). Do not press Ctrl-C.

Checks: AFE log line; normal stop; geometry — at 300 dpi the trimmed photo was 2550 × ~1209 rows,
so 600 dpi should give ~5100 × ~2420 (≈1210 would mean the 11000 table is wrong for this unit);
clipping ≈ 0 %; colour bands; period-4 jitter (seen at 600 dpi before, comparison §A).

### 600 dpi results
- 2026-12-03 08:58:50: **passed.** Log: `AFE from flash: 5=0x109 6=0x108 7=0x10c 2=0x022 3=0x006
  4=0x000` (= bank 3 header from the Windows capture). Status 0xD0 at start, sensor clear at line 2346,
  stop at 4216 (1860 lines later), eject off, motor stopped by itself, status 0xD8; about 10 s in total.
  Files: `runs/afe_flash_600.*`.
- **Geometry correct with upstream's 11000 table:** sensor clear at 2346 vs 1156 at 300 dpi (×2.03);
  output 5100 × 2393 vs 2550 × 1198, aspect 0.4692 vs 0.4698 (300 dpi). So on this unit the upstream
  600 dpi sequence does not squash the image; the 22000 seen in the Windows sequence (comparison B3)
  must go together with other register differences. Draft issue 3, point 1 is therefore moot.
- Tone: `compare.py` 300 vs 600 raw, same photo: clipping 0.00 % in both, percentiles p50–p99 within
  ±10 % (mostly ±3 %).
- Period-4 jitter (spectral peak of the line-to-line difference of the row means at f = 1/4, central
  columns): raw 16 × median, output after upstream's correction 7 ×; 300 dpi raw 0 ×. Visually no
  staircase edges in a 1:1 crop. (Method differs from comparison §A, so the numbers are not directly
  comparable with the ≈16 700 × measured on the Windows-timing replay — **hypothesis:** jitter is much
  weaker with the 11000 table.)
- No colour bands; bank-3 shading lines up.
