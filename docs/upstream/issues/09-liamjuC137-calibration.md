<!-- Posted 2026-12-25 as https://github.com/liamjuC137/plustek-z300-linux/issues/1 (account tangobravopapa80); code read at a7e52af -->
**Title:** Use each scanner's own calibration: `z300_pre_*` already reads it from flash, but the result is discarded

---

Hi, and thanks for publishing this driver! I have another Z300 (07b3:143d, bcdDevice 7.02) and have
been working on the same problem. Your README says the shading data comes from one specific scanner
and that reading it from flash is a possible improvement. I have that working on my unit, and your
own tables suggest it would be a fairly small change here.

I have only read your code (`a7e52af`), not run it on my scanner.

**What the flash contains.** Before each scan, the Windows driver reads a flash bank: `0x20000` for
300 dpi, `0x30000` for 600 dpi. It starts with a 32-byte header, followed by the shading data. The
first six 16-bit words (little-endian) of the header are the scanner's AFE gain/offset values, which
Windows writes to the AFE just before the shading upload:

| header word | 0 | 1 | 2 | 3 | 4 | 5 |
|---|---|---|---|---|---|---|
| AFE register | 5 | 6 | 7 | 2 | 3 | 4 |
| your unit, 300 dpi | 0x00C | 0x00E | 0x015 | 0x027 | 0x012 | 0x00B |
| my unit, 300 dpi | 0x10A | 0x10A | 0x10E | 0x028 | 0x010 | 0x00B |
| your unit, 600 dpi | 0x00D | 0x011 | 0x017 | 0x021 | 0x007 | 0x000 |
| my unit, 600 dpi | 0x109 | 0x108 | 0x10C | 0x022 | 0x006 | 0x000 |

The "your unit" rows are from the flash replies recorded in `z300_tables.h`. They equal the AFE writes
that follow in the same sequence, at both resolutions (`z300_pre_300` ops 903–913, `z300_pre_600`
ops 1415–1425, counting from 0).

The shading upload is the flash data after the header, copied unchanged in blocks of 504 bytes plus
8 filler bytes. In your tables this holds for all 61 blocks at 300 dpi and all 122 at 600 dpi, as it
does on my unit. The filler is not always zero in your 300 dpi recording; it is always zero in mine.

**Why it matters.** I measured this with a different Z300 driver
([bosstschopp-star/plustek-ephoto-z300](https://github.com/bosstschopp-star/plustek-ephoto-z300)), which
read the shading from flash but used AFE values recorded on its author's unit. For the same photo on
my scanner at 300 dpi:

| | photo pixels clipped at 255 (any channel) |
|---|---|
| AFE values from the other unit | 14.1 % |
| my unit's own AFE values | 0.01 % |
| replay of the Windows driver's sequence | 0.01 % |

I have not measured the effect with your driver. It replays both the AFE values and the shading data
from one unit, so I would expect differences on other scanners there too.

**Suggestion.** The `z300_pre_*` sequences already read the whole bank (`Z_CIN`, `wValue 0x8a`,
`wIndex 0x0f`), but `run_seq()` ignores the replies. So no new USB requests are needed:

1. Keep the replies from those reads.
2. Check the header: word 6 is the dpi, the 32-bit value at `0x14` is pixels × 3 and the one at `0x18`
   is pixels (300 dpi: 7650 / 2550, 600 dpi: 15300 / 5100). If it looks wrong, use the recorded
   values as today.
3. Replace the six AFE values and the shading upload with the data from flash.

This only reads flash; nothing is written to it. A useful check on your unit: the patched data should
equal what you send today, apart from the filler bytes.

I have the AFE part in C for the other driver, tested on my unit at 300 and 600 dpi:
[f5311d9](https://github.com/tangobravopapa80/plustek-ephoto-z300/commit/f5311d99b5564839964b38c4753d3182e40a7a63)
(GPL-2.0-or-later, like yours). If you are interested, I can prepare a pull request for your driver;
it would need testing on your scanner as well as mine. I'd also be glad to compare notes more
generally, since we are working on the same scanner.

---
*Disclosure: I recorded the USB traffic and ran the test scans with my own scanner. Reading your code,
the analysis, my driver changes and this text were done with an AI assistant (Claude by Anthropic). I
can't personally vouch for every technical detail, so please check it on your side.*
