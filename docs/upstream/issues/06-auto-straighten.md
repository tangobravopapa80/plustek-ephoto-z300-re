<!-- Posted 2026-11-29 as https://github.com/bosstschopp-star/plustek-ephoto-z300/issues/7 (account tangobravopapa80) -->
**Title:** Feature request: automatic straightening (deskew) in ePhoto Scan — measurements and a working implementation

**Labels (suggested):** enhancement, app

---

Sheet-fed photos often go in slightly crooked. In 3 of 6 scans of the same 6×4" photo on my Z300
(300 and 600 dpi, fed by hand) the photo was tilted by about 2–4° (−2.0°, +2.2°, +4.1°; the others
0–0.3°). The app's automatic crop finds an axis-aligned rectangle, so a tilted photo keeps dark
wedges in the corners (roughly 6–8 % of the cropped area in those scans), and the "Straighten" slider
has to be set by hand for every scan — tedious in "Automatically when inserted" mode. The Windows
software straightens by default (`[Photo] AutoDeskew=1` in ePhoto's `Pref.ini`).

**What I tried (works on my unit):** a switch "Straighten automatically" in the Geometry group
(default on; off in the "No processing" style). The measured tilt is added to the manual
"Straighten" value, so the slider stays available as a fine correction. It is measured once on the
preview and cached in `stats` like the automatic crop, so preview, 1:1 view and export use the same
angle.

How the tilt is measured (`find_skew` in `filters.py`), after a first, simpler version left a
visible residual tilt of a few tenths of a degree:

1. Each photo edge is found by scanning inwards from the image border, per row (left/right) and
   per column (top/bottom), against **that row's own background** — the scanner background is not
   equally dark across the width in the linear (`--enhance=no`) data, so a global threshold either
   misses dark photo areas along an edge or counts part of the background as photo. The threshold
   is a few times the noise of the quietest border strip, and the rise must persist for a few
   pixels (so single bright sensor columns in the lead-in don't count).
2. A robust straight line is fitted to the middle 75 % of each edge (rounded or dark corners are
   left out).
3. Edges that touch the image border (trimmed scans), fit poorly (photo dark at its edge), or
   disagree with the other edges by more than 0.5° are dropped; the remaining edges are averaged,
   weighted by length.
4. Tilts below 0.1° or above 10° are left alone; if no edge is usable it falls back to the
   minimum-area rectangle of the outline.

**Tests so far:**
- Synthetic scans with known tilts from −4.2° to +3.9°, including a photo that is nearly black along
  one edge, a background brightness gradient across the width, 2 % vertical scale difference and
  trimmed images: worst error 0.08°.
- Six real scans from my unit, straightened and auto-cropped: no visible dark wedges; tilts found:
  −1.95°, +2.20°, +4.08°, −0.34°, −0.33° and 0°.
- One limitation: the photo is not a perfect rectangle in the scan (its edges differ by ~0.1–0.3°,
  probably because it turns slightly while being fed), so a single rotation can only average.
- Not yet tested on a larger, varied set of photos or on documents with white backgrounds.

The change is about 160 lines in `app/filters.py` plus a switch in `app/ephoto_scan.py` and two
strings in `app/locale/de.po`. If you are interested, I can open a pull request — or adapt it to a
different approach if you prefer.

---
*Disclosure: I scanned the photos and tried the feature on my own scanner. The analysis, the
implementation and this text were done with an AI assistant (Claude by Anthropic). The numbers come
from measurements on my scans and on synthetic test images, but I can't personally vouch for every
detail — please review it on your side.*
