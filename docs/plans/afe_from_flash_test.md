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
