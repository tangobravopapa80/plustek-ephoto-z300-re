**Title:** How the Windows driver decides where the image ends (SCANCNT at end-of-document + 2000 lines @1200 dpi)

**Labels (suggested):** enhancement, documentation

---

Second-unit observation from Windows driver V6.8.0.1 traffic (usbmon), in case it is useful for the
sensor-controlled end in `sane/ephoto.c` (`SENSOR_TO_SCANLINE_300 = 930`).

**What Windows does during the image readout**

- Before every image block except the first it reads `0x100` once and proceeds when it shows `0x33`
  (scanning) or `0xF3` (bits `0xC0` set). It does **not** read `0x101` during the readout at all —
  only before the first block (`0xC5`/`0xA5`, paper present) and after the stop (`0xDC`, `0xD8`).
- The first time `0x100` reads `0xF3`, it reads `0x10B`, `0x10C`, `0x10D` (your `SCANCNT`) once.
- It then reads exactly **SCANCNT + 500 lines at 300 dpi, SCANCNT + 1000 lines at 600 dpi**
  (= 2000 lines at 1200 dpi, about 1.67"). Blocks are 34 lines; the last `82` header carries the
  remaining bytes, and each block is read as one bulk IN rounded down to 512 bytes plus one bulk IN
  with the rest (e.g. 198 900 = 198 656 + 244).
- The stop (`02=40`, then `25 00 26 00 27 00`) follows within ~20 ms of the last block.

| Scan (same 6×4" photo) | lines delivered when F3 first seen | SCANCNT read then | total lines read | total − SCANCNT |
|---|---|---|---|---|
| 300 dpi #1 | 1734 | 1770 | 2270 | 500 |
| 300 dpi #2 | 1734 | 1801 | 2301 | 500 |
| 300 dpi #3 | 1734 | 1738 | 2238 | 500 |
| 600 dpi | 3570 | 3571 | 4571 | 1000 |

I implemented this rule in a small pyusb prototype; replayed against all four recordings it computes
the same length and sends byte-identical `82` headers (including the shorter last one), and it
worked on the real scanner.

**Questions**

- On your unit, at which line does `0x101` bit `0x08` set during a scan (your `EPHOTO_DEBUG` log
  "paper sensor clear at line …"), and how does that compare with `0x10B..0x10D` read when `0x100`
  first shows `0xF3`? Since Windows never looks at `0x101` during the readout, I can't check the
  930-line rule from my recordings.
- If the two agree, using F3 + SCANCNT would match Windows exactly and avoids depending on the
  block granularity of the `0x101` poll.

---
*Disclosure: I recorded the USB traffic with my own scanner. Decoding the recordings, comparing them
with your code and writing this text were done with an AI assistant (Claude by Anthropic). The
numbers come directly from the recordings, but I can't personally vouch for every interpretation —
please treat them as observations to verify on your side.*
