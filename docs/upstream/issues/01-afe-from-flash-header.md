<!-- Posted 2026-11-29 as https://github.com/bosstschopp-star/plustek-ephoto-z300/issues/5 (account tangobravopapa80) -->
**Title:** AFE gain/offset are per-unit values from the shading flash header — currently hard-coded from one unit

**Labels (suggested):** bug, calibration

---

Hi, and thanks for this driver! I have a second Z300 (07b3:143d, bcdDevice 7.02) and recorded the
Windows driver (V6.8.0.1) with usbmon, so I could cross-check a few things against your
`docs/PROTOCOL.md` on a different unit. Your shading finding (§10: flash data copied unchanged in
504 + 8 byte blocks) holds on my unit too: 61/61 blocks at 300 dpi and 122/122 at 600 dpi are
byte-identical to the flash data read in the same session.

While checking that, I noticed that the **first six 16-bit words of the shading flash header are
the AFE calibration of the unit**. In every scan I recorded (three at 300 dpi, one at 600 dpi), the
Windows driver reads the flash bank and then, right before the shading upload
(`82`/wIndex 1 → `0x10014000`), writes these words to the AFE via `51`/`5D`/`5E`:

| flash header word (u16 LE) | 0 | 1 | 2 | 3 | 4 | 5 |
|---|---|---|---|---|---|---|
| written to AFE register | 5 | 6 | 7 | 2 | 3 | 4 |
| my unit, 300 dpi (bank 2) | 0x10A | 0x10A | 0x10E | 0x28 | 0x10 | 0x0B |
| my unit, 600 dpi (bank 3) | 0x109 | 0x108 | 0x10C | 0x22 | 0x06 | 0x00 |

My 300 dpi header starts `0a 01 0a 01 0e 01 28 00 10 00 0b 00 2c 01 …` (word 6 = 300 dpi, as in
your §4a), and the AFE writes that follow are exactly `51 05 5d 01 5e 0a`, `51 06 5d 01 5e 0a`,
`51 07 5d 01 5e 0e`, `51 02 5d 00 5e 28`, `51 03 5d 00 5e 10`, `51 04 5d 00 5e 0b`.

`sane/ephoto_sequence.h` replays the AFE values recorded on your unit:

| | 5 | 6 | 7 | 2 | 3 | 4 |
|---|---|---|---|---|---|---|
| `ep_seq300` (payload offset 691) | 0x104 | 0x106 | 0x108 | 0x2E | 0x1A | 0x14 |
| `ep_seq600` (payload offset 1546) | 0x103 | 0x106 | 0x104 | 0x29 | 0x12 | 0x0B |

So on any other unit the driver combines that unit's own shading data (from its flash) with your
unit's AFE gain/offset.

**Measured on my unit.** I built the backend from `23846c4` (not installed, loaded via
`SANE_CONFIG_DIR`/`LD_LIBRARY_PATH`) and scanned the same 6×4" colour photo twice at 300 dpi with
`--enhance=no`, using `EPHOTO_DUMP_RAW`:

- **A:** unmodified;
- **B:** identical except the six AFE bytes in `ep_seq300` replaced by my unit's flash-header values.

Both runs otherwise behaved identically (paper sensor clear at line 1768, stop at 2720, no errors).
Comparing the raw dumps (channel offset ∓6 applied) with a replay of the Windows driver's own
sequence on the same unit:

| | photo pixels clipped at 255 (any channel) | vs. Windows (percentiles p10…p99 per channel) |
|---|---|---|
| A — unmodified | **14.1 %** | mid-tones/highlights 9–18 % brighter, shadows ~10 % darker |
| B — own AFE values | 0.01 % | identical within 0.7 % |
| Windows driver | 0.01 % | — |

In A the bright areas of the photo (skin, a light shirt, part of a wall) are blown out; in B they keep
their detail. So on my unit the hard-coded values cause clearly visible highlight clipping, and using
the unit's own header values makes the result match Windows.

**Suggestion:** after reading the shading bank, write AFE registers 5, 6, 7, 2, 3, 4 from header
words 0–5 (same order as Windows), instead of the recorded values. A quick check on your unit: words
0–5 of your bank 2 / bank 3 headers should equal the values in `ep_seq300` / `ep_seq600` above.

Happy to share the relevant control-transfer excerpts (frame numbers, hex) if useful.

---
*Disclosure: I recorded the USB traffic with my own scanner. Decoding the recordings, comparing them
with your code and writing this text were done with an AI assistant (Claude by Anthropic). The
numbers come directly from the recordings, but I can't personally vouch for every interpretation —
please treat them as observations to verify on your side.*
