<!-- Posted 2026-12-23 as https://github.com/bosstschopp-star/plustek-ephoto-z300/issues/8 (account tangobravopapa80) -->
**Title:** Feature request: date taken and description for scanned photos (EXIF), with a working implementation

**Labels (suggested):** enhancement, app

---

Scanned prints have no date of their own: a photo taken in 1978 and scanned today is saved with no
date taken, so photo managers (Shotwell, digiKam, Google Photos, phone galleries) sort it by the scan
or file date. With a few hundred old photos the timeline fills up with "today", and the only record
of what a photo shows is the file name.

**What I tried (works on my unit):** a "Photo details" group at the end of the side panel with two
fields per photo:

- **Date taken.** Old prints are often only known to the year, so it accepts `1978`, `06.1978` /
  `1978-06` or a full date `15.06.1978` / `1978-06-15`. The file formats need a full date, so
  missing parts become the 1st, and the time is set to 12:00 so that a photo manager that converts
  time zones cannot move the photo into the previous day or year. Invalid dates (`juni 78`, future
  dates) mark the field red and stop saving with a message naming the page.
- **Description**, free text (UTF-8, e.g. "Mormors 70-års fødselsdag, Århus").

Details belong to each page, like the other settings, and carry over to the next scan — when
scanning a pile from one album you type them once and only change what differs. Opening a JPEG/PNG/TIFF
that has these fields fills them in again.

**What gets written:**

| Format | Fields |
|---|---|
| JPEG, PNG | EXIF `ImageDescription`, `DateTimeOriginal` (EXIF sub-IFD), `Software` |
| TIFF | the same as tags in IFD0, plus `DateTime`; each page of a multi-page TIFF has its own |
| PDF, text | nothing (left out for now) |

Two details that cost some time and may save you some:

- With Pillow 10.2 (Ubuntu 24.04), a `str` description is written as ASCII with `?` for non-ASCII
  characters; passing UTF-8 bytes works and is read correctly by exiftool/exiv2. The EXIF sub-IFD has
  to be set as a dict (`exif[0x8769] = {0x9003: ...}`); setting it via `get_ifd()` is silently dropped.
- For TIFF, Pillow 10.2 cannot write the EXIF sub-IFD together with `tiff_deflate`
  (libtiff error), so the date goes into IFD0 as a plain tag. Multi-page TIFF is now written page by
  page with `AppendingTiffWriter`, so each page keeps its own tags (`save_all` applies one set to all).

The app's single-key shortcuts (`c`, `0`, `1`, `+`, `-`) are disabled while one of the text fields
has focus — otherwise typing "1978" zooms to 100 %.

**Tests so far:**
- Files saved in every format with sample dates and Danish text, read back with exiftool: date and
  description correct; TIFF compression unchanged.
- Date parser on 12 valid and invalid inputs.
- Automated GUI check (temporary config, no scanner access): fields filled from an opened file,
  invalid date flagged, shortcuts off while typing and restored afterwards, details carried over to
  the next scan, saved file contains the edited values.
- Not yet checked: how individual photo managers display PNG and TIFF dates (JPEG is the most widely
  supported), and the blocked-save message by hand.

The change is about 250 lines: a new `app/photo_meta.py` (date parsing, EXIF/TIFF fields, reading
back), small changes in `app/ephoto_scan.py` and `app/export.py`, and six strings in
`app/locale/de.po`. It is on my fork in commit
[8ccd57b](https://github.com/tangobravopapa80/plustek-ephoto-z300/commit/8ccd57b1ce368bf8277b69622132d9fa314e3ec8)
(branch `z300-improvements`, which also contains the changes from #5–#7). If you are interested, I
can open a pull request with just this feature — or adapt it, e.g. to a different place in the UI
or more fields (place, people).

---
*Disclosure: the idea and the requirements (date and description, per photo, year-only dates) are
mine. The implementation, the tests and this text were done with an AI assistant (Claude by
Anthropic). I can't personally vouch for every detail — please review it on your side.*
