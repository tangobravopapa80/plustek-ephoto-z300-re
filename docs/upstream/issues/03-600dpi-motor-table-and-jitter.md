**Title:** 600 dpi: Windows V6.8.0.1 uploads a 22000 µs scan slope (driver uses 11000); period-4 jitter also seen on a second unit

**Labels (suggested):** question, 600dpi

---

Two 600 dpi observations from a second Z300 with the Windows driver V6.8.0.1 (usbmon recording,
ePhoto post-processing switched off), for comparison with `slope_table()` in `sane/ephoto.c` and
§9 of `docs/PROTOCOL.md`.

**1. Scan slope at 600 dpi**

Before the 600 dpi scan, Windows uploads three identical 512-byte tables to the scan slots
`0x10000000`, `0x10004000`, `0x10008000`: `38461`, then **`22000`** × 255. (At 300 dpi: `25641,
5104, 3866, …` with plateau `1500`, as in your §7.) `LPERIOD` (`0x7E/0x7F`) is `5500` at 600 dpi,
same as in `ep_seq600`. `slope_table()` uses `38461, 11000` for 600 dpi (from the vendor register
log, §5/§9).

With 22000, the 6" photo took 15.5 s from `0F=01` to `0x100 = F3` (300 dpi: 1.56 s), and a replay of
this sequence on Linux gives the same geometry as the Windows output of the same photo (green
correlation 0.977 after registration). Your A4 result (5100 × 7020) suggests 11000 is right on your
setup, so I wonder whether a step-mode register differs between the two sequences or whether the
driver versions differ. Registers that differ between my 300 and 600 dpi Windows sequences:
`0B, 16, 18, 1D, 26–27, 29–2B, 72, 73, 7E–7F, 84, 86–87, A5, AB`.

**2. Period-4 line jitter**

I see the jitter on my unit as well — but only at 600 dpi: the spectrum of the line-to-line
difference has a peak at f = 1/4 of ~16 700 × the median at 600 dpi and ~4 × at 300 dpi (no real
peak). It is present both in my raw Linux scan and in the **Windows output with post-processing
off**, so the Windows driver itself does not correct it (ePhoto's `PhotoEnhance` might).
Do you see it at 300 dpi on your unit? If not, the motor timing at 600 dpi might be the common factor.

Happy to share the exact table bytes and register writes.

---
*Disclosure: I recorded the USB traffic with my own scanner. Decoding the recordings, comparing them
with your code and writing this text were done with an AI assistant (Claude by Anthropic). The
numbers come directly from the recordings, but I can't personally vouch for every interpretation —
please treat them as observations to verify on your side.*
