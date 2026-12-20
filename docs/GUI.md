# MetaClean Desktop GUI

The MetaClean desktop application is an optional PySide6 front end for the
existing MetaClean 2.0.5 backend. It performs the same scans, cleanups,
independent verifications, batch runs and redacted report exports as the CLI,
but presents them in a native window with a dark or light theme.

The CLI remains the authoritative interface. The desktop application never
replaces, patches or bypasses backend logic; it calls the same modules that
`main.py` calls.

## Screenshots

| Scanner: compact results | Cleaner: cleaning plan | Reports: original summary |
| --- | --- | --- |
| ![Scanner](images/scanner-redesign-dark-compact.png) | ![Cleaner](images/gui-2.0.5-cleaner.png) | ![Reports](images/reports-original-design-final.png) |

Additional page captures: [Dashboard](images/gui-2.0.5-dashboard.png),
[Batch Processing](images/gui-2.0.5-batch.png),
[Settings](images/gui-2.0.5-settings.png) and
[Share Check](images/gui-share-check.png).

---

## 1. Requirements

| Requirement | Notes |
| --- | --- |
| Python 3.10+ | Same interpreter used by the CLI. |
| `requirements.txt` | Core backend dependencies (Pillow, pytest). Unchanged by the GUI. |
| `requirements-gui.txt` | Optional desktop dependency: `PySide6-Essentials>=6.8,<7`. |
| ExifTool | Strongly recommended. Without it, cleaning is refused and verification fails closed. |
| `libxcb-cursor0` | Linux Mint / Ubuntu only; required by Qt's `xcb` platform plugin. |

`requirements-gui.txt` is deliberately separate. A user who only needs the CLI
does not have to install Qt.

---

## 2. Installation

### Linux Mint / Ubuntu

```bash
cd ~/MetaClean

# Core CLI dependencies (if not already installed)
./venv/bin/python -m pip install -r requirements.txt

# Optional desktop dependency
./venv/bin/python -m pip install -r requirements-gui.txt

# Qt xcb runtime dependency (required for a normal desktop window)
sudo apt install libxcb-cursor0
```

`libxcb-cursor0` is a system package and is **not** installed automatically by
MetaClean. If it is missing, Qt reports an error similar to:

```text
qt.qpa.plugin: From 6.5.0, xcb-cursor0 or libxcb-cursor0 is needed to load the Qt xcb platform plugin.
Could not load the Qt platform plugin "xcb" in "" even though it was found.
```

Install the package shown above and launch again. Do not use an extracted
`.deb` or a modified `LD_LIBRARY_PATH` as a permanent solution; that is only a
diagnostic workaround.

### Windows

```powershell
cd MetaClean
.\.venv\Scripts\python.exe -m pip install -r requirements-gui.txt
.\run-gui.ps1
```

ExifTool on Windows:

```powershell
winget install OliverBetz.ExifTool
```

The repository configures a Windows GUI CI job in `.github/workflows/ci.yml`,
but its status was not verified in this project environment.

---

## 3. Launching

### Linux

```bash
./run-gui.sh
```

The script changes to the project directory, verifies that the virtual
environment and PySide6 exist, and starts `gui_main.py`.

You can also launch directly:

```bash
./venv/bin/python gui_main.py
```

### Windows

```powershell
.\run-gui.ps1
```

or:

```powershell
.\.venv\Scripts\python.exe gui_main.py
```

### Headless / CI

The GUI test suite and smoke checks use Qt's offscreen platform:

```bash
QT_QPA_PLATFORM=offscreen ./venv/bin/python gui_main.py
```

Offscreen mode is for testing only. It does not prove that the normal `xcb`
desktop launch works.

---

## 4. Pages

| Page | Shortcut | Purpose |
| --- | --- | --- |
| Dashboard | `Ctrl+1` | Session overview, real session counters, recent operations, quick scan/clean. |
| Metadata Scanner | `Ctrl+2` | Read-only scan with image preview, compact privacy score, expandable sensitive findings, GPS/location section and a filterable metadata browser. |
| Privacy Cleaner | `Ctrl+3` | Write a sanitized copy, then run independent verification. |
| Verification | `Ctrl+4` | Re-open and re-scan any image, with optional before/after comparison. |
| Share Check | `Ctrl+5` | Check metadata exposure for a sharing target and prepare a verified safe copy. |
| Batch Processing | `Ctrl+6` | Scan or clean a directory with per-file isolation and progress. |
| Reports | `Ctrl+7` | Build a preview and export a JSON, CSV or HTML report. |
| Settings | `Ctrl+8` | Theme, default scan mode and default output directory. |
| About MetaClean | `Ctrl+9` | Version, scope, security model and limitations. |

Global keyboard shortcuts:

| Shortcut | Action |
| --- | --- |
| `Ctrl+O` | Open image in the current workflow (or Scanner). |
| `Ctrl+V` | Paste actual image data from the clipboard. |
| `Ctrl+R` | Scan or verify, depending on the active page. |
| `Ctrl+Shift+S` | Export/save report from Reports. |
| `Ctrl+1` … `Ctrl+9` | Navigate between pages. |

### Dashboard

- **Files scanned**, **Files cleaned**, **Verified clean** and **Needs
  attention** are computed from `SessionStore` and count unique files.
- Nothing is written to disk. Closing the application clears the counters and
  the recent-operations list.
- `Verified clean` increments only when the backend returns exactly
  `VerificationOutcome.VERIFIED_CLEAN`. `PARTIALLY CLEANED`,
  `SENSITIVE DATA REMAINS` and `VERIFICATION FAILED` never increment it.
- The dashboard never fabricates numbers. Empty sessions show zeros and an
  explicit empty state.

### Metadata Scanner

- One image-input area provides every import method: **Choose from device** dialog, **Paste image** (Ctrl+V), **drag and drop**, and a **path field**. The same area shows the current selection, format/size/dimensions, a selected-image count, and **Remove selection**.
- The path field accepts a typed or pasted path. Press `Enter` or click **Use path**. Relative paths are expanded with `~` but are never resolved before the backend sees them. Pressing `Ctrl+V` while the path field has focus imports an image when the clipboard holds pixels; if the clipboard holds text, it pastes the path text normally.
- The Scanner accepts several images at once. A multi-selection shows the count and is scanned as one batch; the result selector chooses which image's details are displayed.
- Choose, paste, drag-and-drop and manual paths all pass through one validation and scan workflow. Choose, paste and manual load auto-start the scan.
- Invalid, unsupported or unreadable paths show an error banner and leave the previous valid selection untouched.
- Clipboard imports accept actual image pixel data only; text/HTML/URLs are ignored. `QClipboard.image()`, `QClipboard.pixmap()` and `QMimeData.imageData()` are tried, so screenshots and copied browser images work even on Linux systems whose clipboard data has no filename. Pasted images are saved as application-controlled temporary PNG files with restrictive permissions; old files are cleaned up after 24 hours, and a file still in use is never removed.
- A pasted image is clearly labelled **Clipboard image — pixels only** and shows a persistent notice explaining that the pasted copy cannot reveal the original file's hidden metadata, with a **Choose original file** action. Cleaned copies and reports are never suggested inside the disposable clipboard cache; they default to Pictures, Downloads, Documents or the home folder. Temporary cleanup only removes MetaClean's own `clipboard-*.png` regular files and never user outputs, unrelated files or symlinks.
- Scan modes: `standard`, `deep`, `privacy`, `full`. Changing the mode keeps the
  previous result visible but labels it as coming from previous settings, with a
  re-run action; selecting a different image clears it.
- Results are ordered for reading: compact **Privacy Risk**, **Sensitive Data Analysis**, **Location & GPS** (only when GPS data exists), the metadata browser, then file overview, image preview and container analysis.
- **Privacy Risk** shows the backend score and severity, a short explanation, top concerns, and a collapsible **How is this score calculated?** panel with the real formula, per-level contributions, caps and the heuristic disclaimer. It is never presented as a probability.
- **Sensitive Data Analysis** shows summary counters, a raw-tag/assessed/sensitive count breakdown, and expandable finding rows. Each row shows severity, field, category and a value preview; expanded details include the full masked-aware value, why it matters, the recommended action and copy/view controls. Severity counters count only the sensitive findings displayed, not every assessed field.
- **Location & GPS** stays compact with latitude, longitude and altitude, plus a warning. **View GPS Details** reveals every existing GPS field and the copy/map/lookup actions. Reverse geocoding remains opt-in and is never automatic.
- The metadata browser has a compact category rail whose counts match the fields rendered in the browser, search, severity and sensitive-only filters, mask values, expand/collapse all, and copy all. **Informational** groups file, format and technical fields.
- Clean images show a short positive message instead of empty finding rows.
- After a scan, the grouped metadata area opens automatically with search, category/severity filters, sensitive-only filter, value masking and copy actions. Sections are **File Information**, **Camera Information**, **Date & Time**, **Author & Personal Information** and **Other Metadata**. File Information and the core camera/date sections open by default; Author and Other start collapsed. **Hide all metadata** collapses the whole area, and **Show all metadata** restores it. GPS remains in the dedicated **Location & GPS** card above and is not duplicated in the generic list.
- Every metadata property has its own aligned row: label on the left, value beside it, risk indicator where the backend classifies it as sensitive, and a copy-value button. Section headers provide **Copy section**; **Expand all** / **Collapse all** control the whole list.
- Long values show a short preview plus **View**, which opens a read-only plain-text dialog with the complete value. Per-row and section copies use the complete value unless **Mask values** is enabled. While masking is enabled, the GPS card also hides coordinates and geocoded location details, disables its copy/map/lookup actions, and masked sensitive values are excluded from search and filter matching (names remain searchable).
- Loading another image clears the previous image's results immediately.

![Scanner compact results, dark theme](images/scanner-redesign-dark-compact.png)

Light theme: ![Scanner compact results, light theme](images/scanner-redesign-light-compact.png)
- Scanning is read-only; the original file is never modified.

### Optional reverse geocoding

- Disabled by default in **Settings → Privacy & Location Lookup**.
- When enabled, the GPS card shows **Look up location**. A second, per-request confirmation explains that only latitude/longitude will be sent to OpenStreetMap Nominatim.
- Lookups run in a worker thread, use an 8-second timeout, are throttled to at most one request about every 1.1 seconds, and cache successful results in memory for the current run.
- The UI distinguishes approximate city/region results from provider-reported street-level results. It never invents an address.
- No internet connection, provider errors and invalid/missing coordinates are reported gracefully; the rest of the application remains offline.
- The image, filename and metadata are never uploaded. The provider's own privacy policy applies to the request.

### Privacy Cleaner

- The same single image-input area used by the Scanner selects one source image: choose, paste, drag and drop, type a path, or remove the selection.
- Choose a source image and an output path. The suggested output is
  `<stem>_clean<suffix>` in the default output directory (or beside the source).
- A non-destructive preview shows the filename, format, dimensions and file size. **Scan source for sensitive metadata** runs a read-only background scan on demand and reports how many sensitive fields were detected and in which categories.
- Profiles: `basic`, `location`, `personal`, `maximum`, `custom`.
- Custom categories are selected with checkboxes and are passed to the backend
  unchanged.
- Cleaning always writes a new file. The source is never overwritten.
- Changing the output path, profile or custom categories keeps the previous
  cleaning result visible but marks it as coming from previous settings; the
  result is cleared when the source changes or a new clean starts.
- After cleaning, the backend independently verifies the output. The result
  card separates the two facts: the header badge reports only whether the
  cleaning run completed (`CLEANING SUCCEEDED` / `CLEANING FAILED`, neutral or
  danger), while the **INDEPENDENT VERIFICATION** section reports the exact
  backend outcome. Only `VERIFIED CLEAN` receives the green verification
  badge; every partial, remaining-data or failed outcome is labelled
  `NOT VERIFIED CLEAN`. A green success banner is used only for exactly
  `VERIFIED CLEAN`.
- Changing the source, output, profile or custom categories clears the previous
  result so an old outcome cannot be mistaken for the current one.
- Invalid source paths show an error banner and keep the previous valid
  selection and output suggestion.

### Verification

- Re-opens and re-scans the selected image. It never trusts a previous cleaning
  result or exit code.
- Optional expectation: all categories or a named/custom profile.
- Optional comparison against the original image.
- Changing the target or original clears the result; changing the profile or scan
  mode keeps the previous verification visible but marks it as coming from
  previous settings until a new verification runs.
- Shows the exact outcome badge, per-category checks, remaining sensitive
  metadata, residual non-structural tags, limitations and the comparison.

### Share Check

- Pick an image, one sharing platform and one mode (WhatsApp photo/HD
  photo/document, Telegram photo/file, Facebook post/Messenger photo).
- **Check image** runs the local metadata scan in a worker thread and never
  uploads or modifies the image.
- The verdict card reports the profile status badge, the plain-language verdict,
  the heuristic privacy score (labelled as an additive rule-based score, not a
  probability), sensitive categories and fields with values masked as
  `[MASKED]`, scan limitations and copy rules.
- **Prepare safe copy** writes a separate `<name>_safe_copy` file with the
  `maximum` profile and verifies it independently. The result card shows
  `VERIFIED CLEAN`, `RESIDUAL RISK` or `UNVERIFIED`, the output path, whether
  the original stayed unchanged, and masked residual details. A failure or
  verification error is reported as `UNVERIFIED`, never as clean.
- Changing the target, scan mode or selected image clears the previous result
  so it cannot be mistaken for the new settings.
- All shipped profiles report `not measured yet` because
  `experiments/share-check/RESULTS.md` has no measured runs yet. In that state
  the GUI makes no receiver-exposure prediction and displays the exact
  unmeasured verdict. Receiver exposure is shown only from a measured profile
  backed by recorded runs.

### Batch Processing

- **Scan only** is the default and writes no files.
- Cleaning requires an output directory different from the input directory.
- Options: recursive discovery, SHA-256 duplicate skipping, symlink following
  (off by default), profile and maximum file count.
- Symbolic links are skipped unless explicitly enabled; skipped links are
  reported in the summary.
- One corrupt file never aborts the batch.
- Per-file results appear in a table while the batch runs; the window remains
  responsive.
- Each row is classified from the backend outcome as **Verified clean**,
  **Needs review**, **Failed**, **Scanned** or **Skipped**. Failed and
  review-needed rows are listed first, and the final banner only claims success
  when every applicable cleaned output was independently verified clean.
- Changing an option keeps the previous summary visible but marks it as coming
  from previous settings until the batch is re-run; changing the input or output
  directory clears it.
- **Cancel batch** requests cooperative cancellation at the next safe
  checkpoint, which is always between files. The current file is allowed to
  finish its atomic write; completed results are kept, and the remaining files
  are reported as cancelled rather than failed. The same stop can be triggered
  from the status-bar **Cancel** button while a batch or multi-file scan runs.
- **Resume completed files** uses a local, versioned, job-scoped queue keyed by
  path + size + modification time plus the operation, profile, categories, scan
  mode, output directory and relevant options. A scan-only run or a weaker clean
  cannot suppress a different cleaning job. No metadata is stored.
- Closing the window still waits for the active worker instead of terminating a
  thread unsafely.
- Batch summaries are exported through the backend and are redacted by default.

### Reports

- Select a source image, scan mode, format and optional cleaned image.
- **Redact sensitive values and paths** is enabled by default.
- A preview is generated from the real backend report data. HTML previews use
  a display-only Qt-compatible stylesheet because `QTextBrowser` does not
  support CSS grid or CSS custom properties; the exported file keeps the
  backend's original styling.
- Export always calls the backend `export_report`/`export_batch_report`.
- Any change to the source or cleaned image clears the preview. A scan-mode or
  profile change keeps the preview visible but marks it as coming from previous
  settings. A stale or outdated report cannot be exported until it is
  regenerated.
- Unredacted export requires an explicit confirmation dialog.
- Export writes atomically; an existing report is not truncated on failure.

### Settings

Only four preferences are stored in `QSettings`:

| Key | Values |
| --- | --- |
| `appearance/theme` | `dark` (default) or `light` |
| `paths/default_output_dir` | Suggested output directory, or empty |
| `scan/default_mode` | `standard`, `deep`, `privacy` or `full` |
| `privacy/reverse_geocoding` | `false` (default) or `true` |

No scan history, metadata, filenames or reports are persisted. There is no
telemetry and no automatic network access. Reverse geocoding is off by default
and remains a per-request, explicitly confirmed action even when enabled.

### Theme

- Dark is the default; the top-right button switches themes immediately.
- The interface uses graphite surfaces with a warm amber accent, grouped sidebar
  navigation, a stepped workflow strip and rounded cards in both themes.
- Icons and the application mark are re-rendered for the active theme so
  contrast remains readable.
- Theme preference is the only appearance state that survives a restart.

---

## 5. Architecture

```text
gui_main.py
└── metaclean_gui/app.py            QApplication, font, icon, exception hook
    └── main_window.py              sidebar, top bar, page stack, shortcuts
        ├── pages/                  one page per workflow
        │   ├── dashboard.py
        │   ├── scanner.py
        │   ├── cleaner.py
        │   ├── verification.py
        │   ├── share_check.py
        │   ├── batch.py
        │   ├── reports.py
        │   ├── settings.py
        │   └── about.py
        ├── services.py             thin adapters over modules/*
        ├── geocoding.py            optional, confirmed Nominatim lookup
        ├── workers.py              QThread task runner + operation controller
        ├── session.py              in-memory session counters
        ├── settings.py             QSettings wrapper (UI preferences only)
        ├── theme.py                design tokens and QSS
        ├── icons.py                embedded SVG icons and app icon
        ├── util.py                 labels, buttons, confirmations, path scrubbing
        └── widgets/                cards, banners, file selectors, metadata table
```

Key rules:

- `services.py` contains **no** scanning, cleaning, verification, redaction or
  report logic. It only adapts arguments and returns backend objects.
- Every long operation runs in a `TaskRunner` (`QThread`). Widgets are never
  touched from a worker thread; communication is signal-only.
- `OperationController` allows one operation at a time and drives the global
  status bar.
- Confirmation dialogs use plain text, not rich text, so metadata-derived
  strings cannot be interpreted as markup.
- Paths displayed in errors are scrubbed by `scrub_paths()`.
- The GUI does not call `Path.resolve()` before passing a path to the backend;
  the backend's symlink and alias checks must see the original path.
- `geocoding.py` is only called from a worker after the user enables the
  feature and confirms the individual lookup. It never runs on page load,
  scanning, cleaning, verification, batch processing or report export.

---

## 6. Security behaviour

The desktop application inherits every backend protection and adds no new
write path:

- Originals are never modified; cleaning writes a validated copy and replaces
  only the destination.
- Symbolic links are rejected for scan/clean/verify inputs, clean destinations,
  batch directories and report outputs, unless batch symlink following is
  explicitly enabled.
- Cleaned files are written with `0600` permissions.
- Replacement is atomic and identity-checked by the backend.
- Reports are redacted by default; unredacted export requires confirmation.
- CSV formula injection and HTML injection are neutralised by the backend.
- `VERIFIED CLEAN` is displayed only when the backend outcome is exactly
  `VerificationOutcome.VERIFIED_CLEAN`.
- No automatic network requests, telemetry or persistent operation history.
  The only outbound request is the optional reverse-geocoding lookup, which is
  disabled by default and requires explicit per-request confirmation.
- Clipboard images are written to application-controlled temporary files with
  `0600` permissions; clipboard-supplied names and paths are never trusted.
- Worker threads are never terminated unsafely; shutdown waits for the active
  worker, including optional geocoding threads.

See [`THREAT_MODEL.md`](THREAT_MODEL.md) and the main
[README security section](../README.md#16-security-and-safety-design) for the
backend guarantees.

---

## 7. Testing

The GUI tests live in `tests/gui/` and use pytest with native PySide6 event
loops (no pytest-qt). They run with `QT_QPA_PLATFORM=offscreen` and isolated
`QSettings`, so they do not touch the user's desktop configuration.

```bash
# Core/backend suite
./venv/bin/python -m pytest tests --ignore=tests/gui -q

# Desktop GUI suite (Linux, headless)
QT_QPA_PLATFORM=offscreen ./venv/bin/python -m pytest tests/gui -q
```

The GUI suite covers:

- startup and navigation across all nine pages;
- scanner integration and invalid-image handling;
- cleaning plus independent verification;
- exact `VERIFIED CLEAN` handling;
- Share Check unmeasured verdict wording, masked values, target invalidation
  and honest safe-copy states (`VERIFIED CLEAN`, `RESIDUAL RISK`, `UNVERIFIED`);
- batch processing, skipped symlinks and result invalidation;
- report redaction, preview invalidation and stale-state protection;
- manual output paths that must not be overwritten by suggestions;
- worker-thread lifecycle and safe shutdown;
- symlink rejection and error-path safety;
- open/paste/drag/manual-path image import, Enter-to-scan and clipboard safety;
- GPS extraction display, copy coordinates, and sensitive finding presentation;
- grouped metadata sections, aligned label/value rows, long-value previews,
  per-row/section/all copy, collapse/expand, search/category/severity/mask
  filtering and responsive resizing;
- opt-in reverse geocoding: no automatic requests, consent refusal, success, failure
  and no-internet handling (provider calls are mocked in unit tests).

The original backend/CLI tests are unchanged and must keep passing.

---

## 8. Troubleshooting

### `Could not load the Qt platform plugin "xcb"`

Install the missing runtime package:

```bash
sudo apt install libxcb-cursor0
```

Then relaunch `./run-gui.sh`. If the package is already installed, check that
`DISPLAY` is set and that you are running inside a graphical session.

### `The desktop GUI dependency is missing`

```bash
./venv/bin/python -m pip install -r requirements-gui.txt
```

### ExifTool is unavailable

```bash
sudo apt install libimage-exiftool-perl
exiftool -ver
```

Without ExifTool the GUI still scans with the Pillow fallback, but selective
cleaning is refused and verification reports `VERIFICATION FAILED` instead of
claiming a clean result.

### The window opens but some pages look clipped

The minimum window size is 1400×720. Resize the window or maximize it; all
pages are laid out to fit the minimum width without clipping.

### Batch appears to keep running after closing

Closing still waits for the active backend call, because a worker thread cannot
be terminated safely. Use **Cancel batch** to stop at the next file boundary,
then close once the current file finishes.

---

## 9. Limitations

- The GUI is a desktop front end, not a replacement for the CLI.
- Cancellation is cooperative: it stops between files, never during an atomic
  write.
- HTML report previews are rendered with a Qt-compatible stylesheet; they are
  readable but not pixel-identical to a browser.
- Metadata coverage, redaction guarantees and verification limits are the
  backend's limits, documented in the main README and
  [`METHODOLOGY.md`](METHODOLOGY.md).
- Normal `xcb` startup requires the system `libxcb-cursor0` package; the project
  does not install system packages automatically.
