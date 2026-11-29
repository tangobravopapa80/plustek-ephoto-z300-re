<!-- Posted 2026-11-29 as https://github.com/bosstschopp-star/plustek-ephoto-z300/issues/6 (account tangobravopapa80) -->
**Title:** ePhoto Scan crashes on start with libadwaita 1.5 (Ubuntu 24.04): `Adw.Spinner` / `Adw.ButtonRow` need 1.6

**Labels (suggested):** bug, app

---

On a system based on Ubuntu 24.04 LTS, `bash app/install_app.sh` completes, but the app crashes
immediately on start (commit `23846c4`):

```
Traceback (most recent call last):
  File ".../app/ephoto_scan.py", line 1163, in do_activate
    win = Window(self)
  File ".../app/ephoto_scan.py", line 121, in __init__
    self._build()
  File ".../app/ephoto_scan.py", line 216, in _build
    self.spinner = Adw.Spinner(halign=Gtk.Align.END, valign=Gtk.Align.START, visible=False,
AttributeError: 'gi.repository.Adw' object has no attribute 'Spinner'
```

**Environment:** libadwaita 1.5.0 (`libadwaita-1-0 1.5.0-1ubuntu2`, the version in Ubuntu 24.04),
GTK 4.14.5, Python 3.12, Wayland.

**Cause:** the app uses two widgets that were added in libadwaita 1.6: `Adw.Spinner`
(`ephoto_scan.py` lines 216 and 225) and `Adw.ButtonRow` (line 256, "Reset to preset"). Every other
`Adw.*` class the app uses exists in 1.5. The check in `install_app.sh` only tests that `Adw 1` can be
imported, so the install succeeds and the problem only shows up at start.

**Suggested fix:** a small fallback right after the `gi.repository` import in `app/ephoto_scan.py`:

```python
# Compatibility with libadwaita < 1.6 (e.g. Ubuntu 24.04 ships 1.5), which lacks
# Adw.Spinner and Adw.ButtonRow: fall back to Gtk.Spinner and an activatable ActionRow.
if not hasattr(Adw, "Spinner"):
    def _compat_spinner(**kw):
        s = Gtk.Spinner(**kw)
        s.set_spinning(True)
        return s
    Adw.Spinner = _compat_spinner
if not hasattr(Adw, "ButtonRow"):
    class _CompatButtonRow(Adw.ActionRow):
        def __init__(self, **kw):
            super().__init__(activatable=True, **kw)
    Adw.ButtonRow = _CompatButtonRow
```

With this, the app starts on libadwaita 1.5 and runs without errors, and
`--selftest <scan.png> shot.png` renders the full window (auto-crop, presets, and the
"Reset to preset" row). An activatable `Adw.ActionRow` emits the same `activated` signal that the
code connects to, but I haven't clicked through every control and dialog, so there may be other
1.6-only calls I didn't hit. If you'd rather require 1.6, a version check in `install_app.sh`
(`Adw.get_minor_version() >= 6`) with a clear message would at least avoid the crash after a
successful install.

Happy to open a pull request with the fallback if you prefer.

---
*Disclosure: I hit the crash on my own system. Finding the cause, writing the fallback and this text
were done with an AI assistant (Claude by Anthropic). I tested that the app starts and that its
self-test renders, but I can't personally vouch for every detail — please check it on your side.*
