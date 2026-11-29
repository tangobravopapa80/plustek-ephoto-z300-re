# Plan: first hardware runs of the prototype (300 dpi colour)

Status: stage 1 approved 2026-11-29; first run aborted at the ready check after a dropped flash write (see below); fixed; re-approved 2026-11-29 (keep `v=008B i=0007`) (CLAUDE.md: ask before talking to the scanner; only
observed sequences). Full per-transfer listing: `hardware_run_300_plan.txt`
(regenerate with `python3 -m proto.scan --plan --dpi 300`).

## What is sent

Everything is replayed from usbmon captures of the Windows driver, in the original order and
with byte-identical payloads, and never faster than the original timeline. Verified offline:
`python3 -m proto.scan --sim --dpi 300` sends 23 (init) + 179 (scan) OUT transfers identical to
the captures and assembles the image.

| Segment | Source | Steps | OUT transfers |
|---|---|---|---|
| init | `20261129_plugin_init.pcapng` frames 6607–9600 | 368 | 23 |
| wait for paper | read reg 0x101 every 110 ms until bit 0x08 clears (max 120 s) | – | 0 |
| scan | `20261129_autoscan_insert_x2.pcapng` frames 205–5043 (scan 1) | 1180 | 179 |
| cleanup (only on error/Ctrl-C) | same capture, frames 3637–5043 (vendor stop + idle restore) | 53 | 23 |

## Deviations from the captured stream (need approval)

1. **All SPI-flash requests are dropped** (PROTOCOL.md 5): 1029 in init, 513 in the scan
   (`v=008A i=000F/0010` reads, `v=008B i=0009/000B` 4-byte address writes). The calibration data
   that Windows computed from the flash is still uploaded, because it is replayed byte for byte
   from the capture (bulk OUT, 31 232 bytes).
2. **Polling loops** (≥ 2 consecutive reads of one register) are replaced by "read until the value
   the vendor driver saw last" with a timeout of max(2 s, 3 × vendor duration). A timeout aborts.
3. Waiting for the paper uses the vendor's own idle poll (reg 0x101), with our own 120 s limit.

## Requests whose meaning is unknown but which are sent (observed)

| Frame | Request | Data | Where |
|---|---|---|---|
| 6609 | OUT rq=0C v=008B i=26FE | 00 | init |
| 6685 | OUT rq=0C v=008B i=0007 | 01 | init |
| 6663/6669 | OUT rq=0C v=008C i=0010/0013 | 0D | init |
| 237/241, 269/273 | OUT rq=0C v=008C i=0010/0013 | 0D, then 0C | scan start |
| 4947 | OUT rq=0C v=008D i=0000 | 00 | scan end / cleanup |

None of these carries more than one byte, and none looks like an erase/program sequence.

## Known limitation of a pure replay

The scan segment requests exactly the image block lengths of the captured scan (66 blocks,
the last one 214 016 bytes) and stops the motor at the captured time. Use **the same photo,
inserted the same way**. With a different length the run will most likely end with a bulk
timeout → abort → cleanup (stop motor, idle restore); the photo may then have to be pulled out
by hand. Event-driven stopping (on reg 0x100 bits 0xC0, PROTOCOL.md 8a) is the next step after a
successful replay, and will be proposed separately.

## Steps

**Stage 1 – no motor:** init + wait for paper, then stop. Insert the photo; nothing should be
pulled in (the feed is host-initiated). Remove the photo afterwards.
`python3 -m proto.scan --hardware --until-paper --log stage1.log`

**Stage 2 – one scan:** only after stage 1 worked.
`python3 -m proto.scan --hardware --dpi 300 --out scan_300.png --raw-out scan_300.raw --log stage2.log`

## Preconditions
- VM shut down (VirtualBox must not hold the scanner); scanner switched on.
- USB access for the user without root (udev rule, see conversation).
- Ctrl-C at any time triggers the cleanup path.

## Run log
- 2026-11-29, stage 1, run 1: aborted during init at frame 6693: ready poll expected 0x55,
  got 0xAA. Cause: the poll belongs to the dropped flash write `v=008B i=0009` (PROTOCOL.md 3.3).
  No motor movement, interface released. Log: `runs/20261129_stage1.log`.
  Fix: the ready poll directly after a dropped write is dropped as well. Plan diff: 4 ready
  polls (reads) removed (init 6693, 6699, 7393; scan 987); all OUT transfers unchanged;
  simulation passes.
- 2026-11-29, stage 1, run 2: **success**. Init (365 steps) completed, all ready checks 0x55;
  waited for paper, reg 0x101 D8 → D0 when the photo was inserted (~20 s), stopped, released.
  Log: `runs/20261129_stage1_run2.log`.
- 2026-11-29: stage 2 approved by Torben.
- 2026-11-29, stage 2, run 1: **aborted at frame 3393**, cleanup ran. Paper detected, scan started,
  49 of 66 image blocks read (12.7 MB), then reg 0x100 went to F3 (end of document) while the
  replay waited for 0x33 before the next block (the vendor, slightly faster, had read ~53 blocks
  by then). Cleanup sent the vendor stop (02=40, 25..27=00) 2.0 s after F3 (vendor: 0.5 s) and
  the idle restore; interface released. Partial image data was not saved. Log: `runs/20261129_stage2.log`.
  Change for the next run (needs approval): a poll waiting for 0x100 = 0x33 also accepts a value
  with the end-of-document bits set (0xF3) (`commands.poll_satisfied`); reads only, no OUT change.
  Partial image data is now saved on abort (`<raw-out>.partial`).
- 2026-11-29: photo came out fine after run 1 (Torben). Stage 2 rerun with the poll change approved.
- 2026-11-29, stage 2, run 2: **success – first complete scan on Linux.** Paper detected, scan
  started, all 134 bulk IN transfers (66 blocks + tails, 17 365 500 bytes = 2270 lines) received,
  0x100 30 → 33 → F3 → F1 as under Windows, stop and idle restore, interface released, no warnings.
  Image `runs/scan_300.png` (2550 × 2258 after alignment): correct orientation, no colour fringes,
  no visible streaks (background column std < 1 count). Log: `runs/20261129_stage2_run2.log`.
