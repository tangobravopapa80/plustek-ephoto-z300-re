# Local installation of the upstream SANE backend (with this unit's AFE values)

Installed on Torben's system on request (2026-11-29) so the scanner works with SANE software
(GNOME Document Scanner `simple-scan`, XSane, GIMP, `scanimage`).

## What it is
- Upstream: https://github.com/bosstschopp-star/plustek-ephoto-z300, commit `23846c4`, GPL-2.0.
- Built from `build/upstream-ephoto/` (git-ignored). The only change: the AFE gain/offset values in
  `sane/ephoto_sequence.h` are replaced by this unit's values from its flash header (12 bytes):
  300 dpi 0x10A/0x10A/0x10E/0x28/0x10/0x0B, 600 dpi 0x109/0x108/0x10C/0x22/0x06/0x00.
  See upstream issue #5 and `docs/upstream/comparison.md` (B1). These values belong to **this
  scanner only**.
- Tested on this unit: 300 dpi (runs A/B, `docs/plans/upstream_driver_test.md`). **600 dpi with the
  upstream backend has not been tested on this unit** (upstream uses a different motor timing at
  600 dpi than the Windows driver).

- **Update 2026-12-03:** the installed library is now built from `build/upstream-ephoto` commit
  `3455dbb` (private repo `plustek-ephoto-z300-local`): the AFE values are no longer hard-coded but
  read per scan from the unit's own flash header (`EPHOTO_DEBUG=1` logs `AFE from flash: …`);
  `ephoto_sequence.h` is back to upstream's values, used only as a fallback. Tested on this unit at
  300 and 600 dpi (`docs/plans/afe_from_flash_test.md`; 600 dpi geometry and tone correct). Installed by replacing only the library file
  (symlink and `dll.d/ephoto` unchanged).

## Install (three files)
```bash
cd ~/Projekter/Plustek\ Driver
sudo install -m644 build/upstream-ephoto/sane/libsane-ephoto.so.1 /usr/lib/x86_64-linux-gnu/sane/
sudo ln -sf libsane-ephoto.so.1 /usr/lib/x86_64-linux-gnu/sane/libsane-ephoto.so
echo ephoto | sudo tee /etc/sane.d/dll.d/ephoto
scanimage -L        # should list: device `ephoto:ephoto:z300' is a Plustek ePhoto Z300 sheetfed scanner
```
Device access uses the existing udev rule `/etc/udev/rules.d/60-plustek-z300.rules` (group plugdev).

## Uninstall
```bash
sudo rm /usr/lib/x86_64-linux-gnu/sane/libsane-ephoto.so.1 /usr/lib/x86_64-linux-gnu/sane/libsane-ephoto.so /etc/sane.d/dll.d/ephoto
```

## Using it
- **Insert the photo before pressing Scan** (push it gently to the rollers); otherwise the backend
  reports "no documents". It is pulled in when the scan starts.
- Options: resolution 300 / 600, `enhance` (tone curve + sharpening; off = linear data), `trim`
  (cut the dark lead-in/run-out).
- **Do not cancel a running scan** (no cleanup inside the backend). If something goes wrong, switch
  the scanner off with its power button.
- The VirtualBox VM must be shut down (it would otherwise grab the scanner via its USB filter).
- When upstream fixes issue #5, replace this build with the official version.

## The upstream app "ePhoto Scan" (installed 2026-11-29)
- Installed with the upstream script `bash app/install_app.sh` (no sudo) from `build/upstream-ephoto/`:
  a Python venv in `build/upstream-ephoto/app/.venv` (numpy, opencv-python-headless, pyusb from PyPI,
  GTK from the system) and the menu entry
  `~/.local/share/applications/io.github.bosstschopp_star.EphotoScan.desktop`.
- It scans through `scanimage` with the installed backend above, so it uses this unit's AFE values.
- **Continuous scanning:** Scan button dropdown → "Automatically when inserted". A background thread
  then reads reg 0x101 every 0.15 s (read-only, like the Windows driver); a photo that lies still at
  the rollers for 0.8 s starts a scan; the next scan is armed once the photo has left. The default is
  manual; the choice is remembered in `~/.config/ephoto-scan/settings.json`.
- Uninstall: `rm ~/.local/share/applications/io.github.bosstschopp_star.EphotoScan.desktop` and
  `rm -r build/upstream-ephoto/app/.venv` (settings: `rm -r ~/.config/ephoto-scan`).
- **Local fix for libadwaita 1.5** (2026-11-29): the app crashed on start with
  `AttributeError: 'gi.repository.Adw' object has no attribute 'Spinner'`. This system (Ubuntu 24.04
  base) has libadwaita 1.5.0 / GTK 4.14; the app uses `Adw.Spinner` and `Adw.ButtonRow`, which exist only
  from libadwaita 1.6. A small shim right after the imports in `build/upstream-ephoto/app/ephoto_scan.py`
  falls back to `Gtk.Spinner` and an activatable `Adw.ActionRow` when they are missing (all other
  widgets used exist in 1.5). Verified: the app starts, and `--selftest runs/upstream_B.png` renders
  the window with auto-crop working. Possible upstream contribution (support for Ubuntu 24.04 LTS).
- The resolution menu defaults to **600 dpi**; use 300 dpi first (600 dpi untested with this backend).
- **Local feature: automatic straightening** (2026-11-29), like ePhoto's AutoDeskew under Windows.
  New switch "Straighten automatically" (Geometry, default on; off in the "No processing" style).
  `filters.find_skew()` finds the photo outline on the dark background (brighter than the border
  median), takes the minimum-area rectangle of its convex hull and returns the tilt (0.1°–10°,
  otherwise 0). It is measured once on the preview and cached in `stats` like the auto-crop, and is
  added to the manual "Straighten" slider. Checked offline on six scans: tilts of −2.05°, +2.13°,
  +4.10°, −0.30° and 0° were all corrected to 0.00°; the app self-test shows the 2.1° tilted scan
  straight and cropped to 1202 × 1764 px. Possible upstream contribution.
- **Self-tests must not use the user's settings**: `~/.config/ephoto-scan/settings.json` may select
  automatic mode, and then the app reads the paper sensor (and would scan an inserted photo).
  Run tests with a temporary config, e.g. `XDG_CONFIG_HOME=$(mktemp -d) .venv/bin/python ephoto_scan.py --selftest …`.
- **Straightening, version 2** (2026-11-29, after "almost straight, a small tilt remains"):
  the first version used the minimum-area rectangle of the photo outline, with a global
  brightness threshold. That threshold missed dark photo areas along an edge and, in linear raw
  scans, counted the slightly brighter right-hand scanner background as photo (the background
  brightness varies across the width), leaving tilts of a few tenths of a degree — and the first
  check used the same method, so it did not notice. Version 2 (`find_skew` in `filters.py`):
  each edge is found by scanning inwards per row/column against that row's own background
  (rise sustained over a few pixels; threshold from the noise of the quietest border strip);
  straight lines are fitted to the middle 75 % of each edge; edges at the image border
  (trimmed scans), with poor fits, or disagreeing with the others by > 0.5° are dropped; the rest
  are averaged by length. Fallback: minimum-area rectangle.
  Tests: synthetic scans with known tilts (−4.2…+3.9°, with dark edges, background gradient,
  trimmed) — worst error 0.08° (old method: up to 0.09° on the easy cases and failing on the hard
  ones); real scans straightened and cropped show no black wedges (tilts −1.95, +2.20, +4.08,
  −0.34°; the last one was missed by version 1).
