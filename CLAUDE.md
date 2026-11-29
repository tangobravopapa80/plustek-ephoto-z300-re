# Plustek ePhoto Z300 – Linux driver

## Goal
Reverse-engineer the USB protocol of the Plustek ePhoto Z300 (sheet-fed photo scanner)
from USB captures of the vendor driver, and build a working Linux driver:
1. a Python/pyusb prototype that can produce a correct scan, then
2. a SANE backend (or a model entry in an existing backend, see "Chipset").

There is no existing Linux support: the Z300 is not in SANE, and VueScan only drives it
through the vendor's Windows/macOS driver.

## Known facts (keep up to date; mark anything unverified)
- USB vendor ID: `0x07b3` (Plustek)
- USB product ID: `0x143d`, product string "Photo Scanner(M21)", bcdDevice 7.02, USB 2.0 HS
  (**confirmed**, `lsusb -v` 2026-11-29). Not listed in the installed sane `genesys.conf`.
- USB interface: one vendor-specific interface (255/255/255) with bulk IN `0x81`, bulk OUT `0x02`
  (512 B each), interrupt IN `0x83` (1 B, bInterval 8). **confirmed** (`lsusb -v`).
- Chipset: **confirmed Genesys Logic** (exact part unknown). The macOS vendor library
  `ScanApi.framework` (driver V2.5.14.0) contains C++ classes `CAsic`, `CGL846`, `CGL125`, `CGL126`,
  `CGL128`. Which one the Z300 uses is not visible in the files; it is presumably chosen at runtime
  from the chip ID. **hypothesis**: GL12x (AHBClock 60 + AFE via regs 0x51/0x5d/0x5e as in the other
  newer models). Settle it with the plug-in capture. Only GL846 and GL124 exist in sane `genesys`.
- Vendor model parameters: `ScanApi.framework/Versions/A/Resources/ScanInfoVID_07B3_PID_143D.plist`
  (macOS driver) holds the register init table (key "0": address/value pairs), AFE register addresses,
  motor curves, sheet-fed areas, 300/600 dpi modes, PhysicalDpi 600, HWDPI 1200, MOTORDPI 300.
  This is data from the user's own vendor copy; read it at runtime, do not commit it.
- **WARNING:** the plist has `SaveShadingToFlash=1`, `FlashRAM=1` and `flash_addr_sheetfed_300/600`:
  the vendor driver stores calibration in the scanner's flash. Our driver must never do this;
  treat those transfers in captures as off-limits for replay.
- Windows driver V6.8.0.1: INF `PlkPhotoSeries007_x64.inf` maps `USB\VID_07b3&PID_143D` to "M21".
  InstallShield cabs unpacked to `vendor/win/cab/` (1435 files). The scan driver is
  `vendor/win/cab/DRV_G42050/Scanapi.dll` (+ `_x64`), and its model file `ScanApi_07b3_143d.ini`
  (internal module name `M21U`) matches the macOS plist (same flash/shading keys).
  RTTI in `Scanapi.dll`: `CAsic`, `CGL846`, `CGL843Ex`, `CGL125`, `CGL126`, `CGL128`; the chip is
  still not pinned to one class (**hypothesis**: GL12x).
- Chipset check (done 2026-11-29): originally started with with `strings vendor/win/*.dll | grep -iE 'gl8|genesys|lm98|rts'`.
  If it is a Genesys GL84x part, the target is a new model definition in the
  sane-backends `genesys` backend, not a new backend. That changes the whole plan.
- Hardware: sheet-fed, CIS sensor, colour. Resolutions: TODO (verify from the vendor UI).

## Repository layout
```
captures/      raw .pcapng captures + one .md note per capture (what was done, settings)
vendor/        unpacked Windows/macOS drivers (local only, git-ignored, never committed)
analysis/      scripts that parse captures (tshark -> JSON), diff and decode tools
docs/PROTOCOL.md   the protocol spec: single source of truth for all findings
proto/         Python prototype driver (pyusb, numpy, Pillow)
sane/          SANE backend code (later phase)
```

## Capture workflow
- Windows runs in a **VirtualBox** VM (not QEMU; `VBoxManage` is installed, `virsh` is not), with the
  scanner attached via VirtualBox USB passthrough (`VBoxManage controlvm <vm> usbattach <uuid>` or
  Devices > USB). Capture on the Linux host with usbmon:
  `sudo modprobe usbmon`, then `sudo tshark -i usbmonN -w - > captures/<file>.pcapng`
  (stdout redirect, because root cannot write into the ecryptfs home), filtered later with
  `usb.bus_id == B && usb.device_address == D`. The address changes when the device re-enumerates.
- **Bulk image data is only captured with the IOMMU in passthrough mode.** With the default
  translated mode (`DMA-FQ`) the IOMMU merges scatter-gather lists and usbmon records large bulk
  transfers without payload (data flag `D`). For scan captures boot once with `iommu=pt`
  (press `e` in GRUB, append to the `linux` line); check with
  `cat /sys/kernel/iommu_groups/*/type` (should say `identity`).
- usbmon also truncates every URB to 245 760 bytes (max ring 1 228 800 / 5); the scanner reads
  260 096-byte blocks, so ~5 % of the image is lost. For complete image data use VirtualBox's own
  USB sniffer (VirtualBox 7.2.6, no root needed, VM must be powered off when set; it records from
  VM start until shutdown):
  `VBoxManage setextradata "Plustek ePhoto Z300 - Windows 10" "VBoxInternal/Devices/usb-xhci/0/LUN#1/Config/CaptureFilename" "/home/torbenbp/Projekter/Plustek Driver/captures/<name>.pcapng"`
  (absolute path, no `~`). The scanner is on xHCI root hub **LUN#1**; LUN#0 records nothing.
  The file is overwritten at every VM start, so rename it right after shutdown.
  Remove the key again with an empty value (`... CaptureFilename ""`).
  VirtualBox logs control transfers as split setup/data stages (see capture note `*_vbox.md`).
- Start the capture first, then attach the scanner to the running VM. If the scanner is already
  attached, or the VM is not running, the capture holds no driver traffic (seen in
  `20261129_plugin_init.pcapng`: only 3 host descriptor reads, frames 1-6).
- Name captures `YYYYMMDD_<action>_<dpi>_<notes>.pcapng`, e.g. `20261201_scan_300_colour_6x4.pcapng`.
- Change one setting per capture (resolution, size, colour mode, calibration on/off),
  so comparing two captures shows what that setting controls.
- Always also capture plug-in/initialisation, idle, calibration and error cases
  (no paper, paper jam) separately.
- Keep the Windows scan output next to the capture to compare image quality later.

## Documenting findings
- Every claim in `docs/PROTOCOL.md` cites its evidence (capture file + frame numbers)
  and is marked **confirmed** or **hypothesis**.
- Update PROTOCOL.md as soon as a finding is confirmed, before writing code that relies on it.
- Describe vendor behaviour in our own words. Do not paste decompiled code into the repo.

## Rules for working with the real hardware
- Ask Torben before running anything that talks to the physical scanner.
- Only send command sequences that have been observed in a capture. Anything new or
  modified (different register values, untested opcodes) needs explicit approval first.
- Never write to anything that looks like flash, EEPROM or a firmware-update path.
- Every script that drives the device must have a cleanup path (stop motor, lamp off,
  release interface) that also runs on exceptions and Ctrl-C.
- Do not run the feed motor for long without confirmed paper-sensor handling.

## Vendor files and legal
- The work is limited to interoperability (EU Software Directive art. 6, implemented in
  Danish copyright law). Decompile only what is needed to talk to the device.
- Never commit vendor binaries, firmware blobs or decompiled listings. If the device needs
  firmware uploaded, the driver extracts it from the user's own copy of the vendor driver.
- Treat everything in `vendor/` as untrusted: never run vendor installers on the host, and
  run Python that reads those files with `python -I`.

## Code conventions
- Python 3, type hints, small modules: `usb_io.py` (transport), `commands.py`
  (named commands/registers from PROTOCOL.md), `scan.py` (high-level scan), `image.py`
  (line assembly, calibration, colour).
- No magic numbers in code: every register/opcode gets a named constant with a comment
  pointing to its PROTOCOL.md section.
- Log all USB traffic at debug level in a format diffable against tshark output.
- Analysis scripts must run offline on captures alone, without the scanner attached.
- SANE phase: C, following sane-backends coding style and backend structure.

## Commands
- Prototype (run from the repo root; segments in `proto/segments.toml`):
  - `python3 -m proto.scan --plan --dpi 300` prints every transfer that would be sent (for approval)
  - `python3 -m proto.scan --sim --dpi 300 --out sim.png` offline test against the captures
  - `python3 -m proto.scan --hardware --until-paper --log s1.log` stage 1 (init + paper sensor, no motor)
  - `python3 -m proto.scan --hardware --dpi 300 --out scan.png --log s2.log` full scan (approved plan only)
  - `--event-driven` reads until the end of the document (PROTOCOL.md 8c) instead of the captured
    block count; `--scan-segment/--stop-segment scan_300_b|c` for offline validation on other scans
  - Plans awaiting/with approval: `docs/plans/`
- Decode a capture: `python3 analysis/decode.py captures/<file>.pcapng` (text; `--json` for JSON lines;
  finds the device by `--vid/--pid`, default 07b3:143d, or `--addr N`). Detects usbmon vs. VirtualBox
  sniffer format (`--format auto|usbmon|vbox`). Incomplete payloads are flagged `TRUNC(captured/actual)`.
- Capture formats complement each other: **usbmon** has complete control traffic but bulk IN cut at
  245 760 B/URB; **VirtualBox** has complete bulk data but control OUT data cut at 8 bytes (large
  register-table writes). For a full picture of a scan, capture it both ways.
- Rebuild the image from a capture: `python3 analysis/extract_image.py captures/<file>.pcapng --dpi 300|600
  --out x.png [--align] [--mirror] [--gamma 2.1]` (use a VirtualBox capture for complete data)
- TODO: compare two captures, e.g. `python analysis/diff.py a.pcapng b.pcapng`

## Definition of done (prototype)
A 6x4" colour photo scanned on Linux at 300 and 600 dpi, with no visible streaks or
colour cast, and comparable to the Windows driver's scan of the same photo.
