**Title:** Tone curve: Windows output without ePhoto post-processing keeps black near 0 (en_curve_y starts at 39.9)

**Labels (suggested):** image quality

---

Measurement from a second Z300, Windows driver V6.8.0.1, in case it helps with `en_curve_y` in
`sane/enhance.h`.

**ePhoto applies extra processing by default.** The default `Pref.ini` has, under `[Photo]`,
`AutoDeskew=1`, `PhotoEnhance=1`, `RemoveStreak=1`, and under `[ICCProfile]` `ApplyICC=1`
(profile `Photo Scanner(M21).icm`). With all four switched off, the Windows output of a 600 dpi scan
is exactly: raw → channel alignment (∓12 lines) → left-right mirror → first 4541 of the 4547 aligned
lines → a per-channel tone curve. No cropping (the crop comes from AutoDeskew). The gamma tables
uploaded to `0x01000000/0200/0400` are the identity (255, 511, …, 65535), so the curve is applied
in software.

Median Windows output value per raw value (same scan, registered pixel by pixel), compared with
`en_curve_y`:

| raw | 5 | 10 | 20 | 40 | 80 | 120 | 160 | 200 | 240 |
|---|---|---|---|---|---|---|---|---|---|
| Windows R | 12 | 41 | 75 | 115 | 161 | 194 | 215 | 236 | 247 |
| Windows G | 14 | 46 | 78 | 115 | 160 | 190 | 212 | 232 | 249 |
| Windows B | 6 | 35 | 68 | 103 | 154 | 182 | 210 | 230 | 247 |
| `en_curve_y` | 47.5 | 55.1 | 73.6 | 113.2 | 158.7 | 188.2 | 211.8 | 230.4 | 245.2 |

Mid-tones and highlights agree within ~3 counts. In the shadows the driver curve lifts black to
~40, while Windows keeps it near 0, and Windows uses slightly different curves per channel (blue
lower). If your reference scans were made with ePhoto's defaults, `PhotoEnhance` or the ICC profile
might explain the lifted shadows.

Measured on one photo; I can repeat it on a test chart if that helps.

---
*Disclosure: I recorded the USB traffic with my own scanner. Decoding the recordings, comparing them
with your code and writing this text were done with an AI assistant (Claude by Anthropic). The
numbers come directly from the recordings, but I can't personally vouch for every interpretation —
please treat them as observations to verify on your side.*
