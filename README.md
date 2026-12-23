# MetaClean

### Image Metadata Intelligence, Privacy Analysis, and Sanitization Platform

MetaClean is an **Image Metadata Intelligence, Privacy Analysis, and Sanitization Platform** with both a **desktop graphical interface (GUI)** and a **command-line interface (CLI)**. It inspects image metadata, explains the privacy exposure, removes selected metadata into a new copy, independently verifies the result, and produces privacy-conscious reports.

**Python 3.10+** · **PySide6 desktop GUI** · **ExifTool backend with Pillow fallback** · **Version 2.0.5** · **MIT License**

## 1. Introduction

Images carry more than pixels. Embedded metadata can contain GPS coordinates, capture times, camera and lens identities, serial numbers, author names, contact details, editing history, embedded thumbnails, and vendor-specific MakerNotes. Publishing an image without examining those fields can expose a home address, a workplace, a daily routine, or the device that produced it.

MetaClean supports a complete privacy workflow:

1. **Scan** image metadata across EXIF, GPS, IPTC, XMP, MakerNotes, ICC profiles, thumbnails, and container structure.
2. **Analyze** findings with human-readable explanations and a documented privacy taxonomy.
3. **Clean** metadata using selectable profiles or explicit categories, always writing a new copy.
4. **Verify** the output independently instead of trusting a success exit code.
5. **Report** the result as redacted JSON, CSV, or HTML.

The GUI and CLI share the same backend modules. The CLI remains the authoritative, scriptable interface; the desktop application is an optional front end for interactive work.

> **Important:** Metadata availability depends on the image, its source, and the software that created or edited it. A scan cannot prove that every possible form of hidden information has been detected. Privacy scores are explanatory heuristics, not scientifically validated risk measurements.

## 2. Dashboard

The latest desktop redesign uses graphite surfaces, a warm amber accent, grouped sidebar navigation, a stepped workflow strip, and rounded cards in both themes.

![MetaClean desktop dashboard in dark theme](docs/images/gui-2.0.5-dashboard.png)

*MetaClean Desktop — dark theme dashboard populated with real session data.*

## MetaClean Web Demo

A free, **100% client-side** browser demo is available at
**[https://mobadawyx4.github.io/MetaClean/](https://mobadawyx4.github.io/MetaClean/)**.
It runs entirely in the browser with no uploads, analytics, or external runtime
requests; sources live in [`web-demo/`](web-demo/).

The Web Demo is intentionally lighter than the desktop product:

- JPEG, PNG and WebP only — no TIFF/BMP, no batch, no Share Check, no reports.
- Shallower parser than the desktop ExifTool engine.
- Simplified additive privacy heuristic, not the desktop ruleset.
- Cleaning re-encodes the image through the browser canvas (pixels and
  compression change; ICC profiles and animation may be lost) instead of
  surgical metadata editing, and stripped metadata cannot be recovered.
- No anonymity guarantee; the original file is never modified.

Use the desktop GUI/CLI below when you need the full engine, batch processing,
Share Check, reports, or metadata-preserving surgery.

## Table of Contents

1. [Introduction](#1-introduction)
2. [Dashboard](#2-dashboard)
3. [Project Overview](#3-project-overview)
4. [Key Features](#4-key-features)
5. [Screenshots](#5-screenshots)
6. [GUI and CLI Installation](#6-gui-and-cli-installation)
7. [Quick Start](#7-quick-start)
8. [Desktop GUI Usage](#8-desktop-gui-usage)
9. [CLI Commands](#9-cli-commands)
10. [Scan Modes](#10-scan-modes)
11. [Cleaning Profiles](#11-cleaning-profiles)
12. [Verification](#12-verification)
13. [Batch Processing](#13-batch-processing)
14. [Reports and Privacy](#14-reports-and-privacy)
15. [Security and Safety](#15-security-and-safety)
16. [Supported Formats](#16-supported-formats)
17. [Testing](#17-testing)
18. [Limitations](#18-limitations)
19. [Project Structure](#19-project-structure)
20. [Documentation](#20-documentation)
21. [License](#21-license)

## 3. Project Overview

MetaClean is a cybersecurity graduation project focused on the metadata that cameras, phones, editors, and publishing tools leave inside image files. It combines exhaustive extraction with a transparent privacy analysis and a non-destructive sanitization engine.

### Two interfaces, one engine

| Interface | Purpose |
| --- | --- |
| Desktop GUI | Guided scanning, privacy review, cleaning, verification, batch processing, and report export with dark/light themes. |
| CLI | Scriptable scanning, cleaning, verification, batch runs, reports, JSON output, and stable exit codes for automation. |

### What is new in 2.0

- **Exhaustive extraction:** structured XMP/IPTC parsing, raw numeric values, MakerNotes families, embedded thumbnails, and container structure.
- **Provenance for every tag:** group, family, category, raw value, human-readable value, inferred type, extraction status, and derived flag.
- **Deep file analysis:** container/extension mismatch, MIME type, bit depth, colour model, frames, ICC profiles, trailing data after the end marker, and timestamp inconsistencies. Findings are classified as `CONFIRMED`, `SUSPICIOUS`, or `INFORMATIONAL`.
- **Five-level privacy taxonomy:** `INFORMATIONAL`, `LOW`, `MEDIUM`, `HIGH`, and `CRITICAL`, with documented weights and caps.
- **Sanitization profiles:** `basic`, `location`, `personal`, `maximum`, and `custom`.
- **Explicit verification outcomes:** `VERIFIED CLEAN`, `PARTIALLY CLEANED`, `SENSITIVE DATA REMAINS`, and `VERIFICATION FAILED`.
- **Before/after comparison:** removed, remaining, changed, and newly introduced tags, plus risk-score delta.
- **Professional CLI:** deep/privacy/full modes, `info`, `--verbose`, `--quiet`, `--no-color`, `--format`, redaction controls, and stable exit codes.
- **Batch safety:** scan-only mode, SHA-256 duplicate skipping, symlink refusal by default, output-directory exclusion, and per-file isolation.
- **Redesigned desktop GUI:** grouped navigation, dark/light themes, aligned metadata rows, collapsible sections, a compact risk summary with score details, expandable sensitive findings, copy actions, search and filters, GPS consent flow, and report previews.

## 4. Key Features

### Desktop GUI

- Modern redesigned interface with dark and light themes.
- Image loading through one shared area: **Choose from device**, **Paste image** (`Ctrl+V`), **manual path input**, and **drag-and-drop**, with explicit selection removal and multi-image scanning.
- Image preview and file facts before and after scanning.
- Organized, collapsible metadata sections: File Information, Camera Information, Date & Time, Author & Personal Information, and Other Metadata.
- Search by metadata name or value, category filtering, severity filtering, and sensitive-only filtering.
- GPS information with decimal coordinates, raw values, copy coordinates, map opening, and optional reverse geocoding; **Mask values** masks GPS details and disables its copy, map and lookup actions.
- **Sensitive Data Analysis** with expandable finding rows, severity counters, explanation, recommended action, and cleaning-category targeting.
- Copy an individual value, a whole section, or all visible metadata.
- Full-value viewing for long fields and **Mask values** for screen sharing.
- Privacy Cleaner with every backend cleaning profile and custom category selection.
- Independent verification with exact outcome reporting.
- Batch processing with progress, per-file results, and summary counts.
- JSON, CSV, and HTML report previews and secure export.
- Keyboard shortcuts for page navigation and common workflows.

### Core engine and CLI

- Read-only scanning that never modifies the input file.
- Independent privacy analysis with human-readable explanations and recommendations.
- Non-destructive cleaning onto a temporary copy that is atomically moved into place.
- Output validation before success is reported: the cleaned file must remain a readable image with matching dimensions.
- Independent verification that re-opens the output instead of trusting ExifTool's exit code.
- Batch processing with error isolation and collision-free destinations.
- JSON audit reports, per-tag CSV exports, and self-contained HTML reports.
- Redaction by default; unredacted export is explicit and warns before writing sensitive values.
- No automatic network access and no execution of metadata content. The optional desktop reverse-geocoding lookup is disabled by default and requires explicit confirmation before coordinates are sent.

## 5. Screenshots

All screenshots below are captured from the running desktop application, not mockups or generated illustrations. The sample image uses fictional camera, author and GPS values.

### Application pages (2.0.5 captures)

| Dashboard | Metadata Scanner |
| --- | --- |
| ![Dashboard with real session counters](docs/images/gui-2.0.5-dashboard.png) | ![Scanner with a real privacy-risk summary](docs/images/gui-2.0.5-scanner.png) |
| **Privacy Cleaner** | **Batch Processing** |
| ![Cleaner with an automatic cleaning plan](docs/images/gui-2.0.5-cleaner.png) | ![Batch processing setup and empty state](docs/images/gui-2.0.5-batch.png) |
| **Reports** | **Settings** |
| ![Reports with a real redacted JSON preview](docs/images/gui-2.0.5-reports.png) | ![Settings appearance and defaults](docs/images/gui-2.0.5-settings.png) |

Share Check page with a synthetic fixture and masked findings:
![Share Check verdict and safe-copy controls](docs/images/gui-share-check.png)

### Scanner results at a glance

The redesigned Scanner leads with a compact Privacy Risk summary, then expandable Sensitive Data findings, GPS details only when coordinates exist, and the full metadata browser.

| Dark theme — compact results | Light theme — compact results |
| --- | --- |
| ![MetaClean Scanner compact results in dark theme](docs/images/scanner-redesign-dark-compact.png) | ![MetaClean Scanner compact results in light theme](docs/images/scanner-redesign-light-compact.png) |

### Score details and sensitive findings

The risk card exposes the real scoring formula, component contributions and caps on demand. Sensitive findings show severity, field, category and a value preview; expanding a row reveals the full masked-aware value, why it matters, the recommended action and copy/view controls.

![Expanded sensitive finding with score details](docs/images/scanner-redesign-finding-expanded.png)

### GPS and metadata browsing

GPS stays compact until expanded, and coordinates are shown only when the image actually contains them. The metadata browser provides category navigation, search, severity and sensitive-only filters, masking, and per-value, per-section and full copies.

| GPS collapsed | GPS expanded |
| --- | --- |
| ![Scanner GPS collapsed](docs/images/scanner-redesign-gps-collapsed.png) | ![Scanner GPS expanded](docs/images/scanner-redesign-gps-expanded.png) |
| **Metadata browser** | **File overview and preview** |
| ![Scanner metadata browser](docs/images/scanner-redesign-metadata-browser.png) | ![Scanner file overview and image preview](docs/images/scanner-redesign-file-preview.png) |

### Reports

Reports keeps its original summary card and redacted preview/export workflow.

| Dark theme | Light theme |
| --- | --- |
| ![Reports preview with the original risk summary card](docs/images/reports-original-design-final.png) | ![Reports preview in light theme](docs/images/reports-original-design-light-final.png) |

## 6. GUI and CLI Installation

### Requirements

| Requirement | Notes |
| --- | --- |
| Python 3.10+ | Used by both the CLI and the desktop GUI. |
| `pip` and `venv` | Standard Python packaging tools. |
| ExifTool | Strongly recommended. The Pillow fallback cannot fully inspect IPTC, XMP, or MakerNotes. |
| `PySide6-Essentials` | Optional GUI dependency from `requirements-gui.txt`. |
| `libxcb-cursor0` | Linux Mint / Ubuntu Qt `xcb` runtime; required for the GUI window. |
| Git | Required only when cloning the repository. |

### Desktop GUI — Linux Mint / Ubuntu

The GUI dependency is separate from the CLI dependency, so a CLI-only installation does not need Qt.

```bash
sudo apt update
sudo apt install -y git python3 python3-pip python3-venv \
    libimage-exiftool-perl libxcb-cursor0

git clone https://github.com/mobadawyx4/MetaClean.git
cd MetaClean

python3 -m venv venv
./venv/bin/python -m pip install --upgrade pip
./venv/bin/python -m pip install -r requirements.txt
./venv/bin/python -m pip install -r requirements-gui.txt

./run-gui.sh
```

Alternatively, install the backend/CLI with the provided installer and add the GUI dependency afterward:

```bash
./install.sh
./venv/bin/python -m pip install -r requirements-gui.txt
sudo apt install libxcb-cursor0
./run-gui.sh
```

You can also launch the GUI directly:

```bash
./venv/bin/python gui_main.py
```

`libxcb-cursor0` is a system package. MetaClean documents the command but never installs system packages on its own. Without it, Qt cannot load the `xcb` platform plugin and no window appears.

### CLI — Linux / POSIX

Option A — installer:

```bash
sudo apt update
sudo apt install -y git python3 python3-pip python3-venv libimage-exiftool-perl
git clone https://github.com/mobadawyx4/MetaClean.git
cd MetaClean
chmod +x install.sh
./install.sh
./run.sh info
```

Option B — manual installation:

```bash
sudo apt install -y python3 python3-pip python3-venv libimage-exiftool-perl
cd ~/MetaClean
python3 -m venv venv
./venv/bin/python -m pip install --upgrade pip
./venv/bin/python -m pip install -r requirements.txt
./venv/bin/python main.py info
```

Verify the backend:

```bash
exiftool -ver
./venv/bin/python main.py info
```

### Windows — CLI

The repository includes Windows CLI installer and launcher scripts:

```powershell
git clone https://github.com/mobadawyx4/MetaClean.git
cd MetaClean
Set-ExecutionPolicy -Scope Process Bypass
.\install.ps1
.\run.ps1 info
```

`install.ps1` creates `.venv` and installs `requirements.txt`. `run.ps1` launches the CLI.

The desktop GUI has been verified on Linux in this project environment. The repository includes `run-gui.ps1` and a Windows GUI CI job, but **Windows GUI compatibility has not been tested here and the Windows CI workflow status was not verified**; validate the local Qt runtime before relying on it.

## 7. Quick Start

### CLI

```bash
# 1. Inspect metadata and privacy risk
./venv/bin/python main.py scan photo.jpg

# 2. Remove all supported metadata into a new file
./venv/bin/python main.py clean photo.jpg --profile maximum --yes

# 3. Verify the result independently
./venv/bin/python main.py verify photo_clean.jpg --profile maximum --original photo.jpg
```

Running `main.py` with no arguments opens the interactive menu; `main.py photo.jpg` is a shortcut for `scan`.

### Desktop GUI

```bash
./run-gui.sh
```

Then open, paste, or drop an image into the Scanner. Scan results show the privacy score, sensitive findings, GPS details, and grouped metadata sections. Use **Open in Cleaner** or navigate to **Privacy Cleaner** to sanitize the image and verify the output.

## 8. Desktop GUI Usage

### Pages and shortcuts

| Page | Shortcut | Purpose |
| --- | --- | --- |
| Dashboard | `Ctrl+1` | Session counters, recent operations, quick scan/clean. |
| Metadata Scanner | `Ctrl+2` | Read-only scan with preview, sensitive findings, GPS and grouped metadata sections. |
| Privacy Cleaner | `Ctrl+3` | Write a sanitized copy, then verify it independently. |
| Verification | `Ctrl+4` | Re-open and re-scan any image, with optional comparison. |
| Share Check | `Ctrl+5` | Check what metadata may travel with an image and prepare a verified safe copy. |
| Batch Processing | `Ctrl+6` | Scan or clean a directory with per-file isolation. |
| Reports | `Ctrl+7` | Preview and export JSON, CSV or HTML reports. |
| Settings | `Ctrl+8` | Theme, default scan mode and default output directory. |
| About MetaClean | `Ctrl+9` | Version, scope, security model and limitations. |

### Share Check

Share Check estimates what metadata could travel with an image before you share
it. It is local, read-only and uploads nothing:

- Pick a supported platform and mode (WhatsApp photo/HD photo/document,
  Telegram photo/file, Facebook post/Messenger photo).
- **Check image** reports sensitive metadata categories with values masked as
  `[MASKED]`, the heuristic privacy score and the profile status.
- **Prepare safe copy** cleans a separate `<name>_safe_copy` file with the
  `maximum` profile and verifies it independently. The original is never
  modified. The result is reported honestly as `VERIFIED CLEAN`,
  `RESIDUAL RISK` or `UNVERIFIED`, with its output path.

**Platform behavior is not measured yet.** All shipped platform profiles report
`not measured yet` and make no receiver-exposure prediction because
`experiments/share-check/RESULTS.md` contains no recorded runs. The unmeasured
verdict is intentionally explicit: *“Platform behavior not measured yet — do
not rely on the platform to strip this; prepare a safe copy.”* Platform
stripping is never guaranteed, and metadata stripped by a platform cannot be
recovered from the received copy; cleaning before sending is the protection.
The privacy score is an additive heuristic, not a probability.

Profiles stay `not measured yet` until Mohamed completes the manual runs in
[`experiments/share-check/PROTOCOL.md`](experiments/share-check/PROTOCOL.md),
records each `VALID` row in
[`experiments/share-check/RESULTS.md`](experiments/share-check/RESULTS.md), and
generates the matching reports with `experiments/share-check/compare.py`.
`modules/share_check_profiles.py` audits every encoded claim against those
results; an unmeasured profile can never carry a date, run ID, category claim
or resize/recompression note.

### Workflow shortcuts

| Shortcut | Action |
| --- | --- |
| `Ctrl+O` | Open an image in the current workflow, or in the Scanner. |
| `Ctrl+V` | Paste actual image data from the clipboard. |
| `Ctrl+R` | Scan or verify, depending on the active page. |
| `Ctrl+Shift+S` | Export/save a report from Reports. |

### Importing images

The Scanner and Cleaner use the same single image-input area:

- **Choose from device:** native file dialog with supported-image filtering.
- **Paste image / Ctrl+V:** accepts actual image pixel data only; clipboard text, HTML, and URLs are ignored.
- **Path field:** type or paste a path and press `Enter` or click **Use path**.
- **Remove selection:** clears the current image(s) and the related page state.
- **Drag and drop:** drop image files or image data onto the image input or the Scanner/Cleaner page.

The Scanner accepts several images at once and shows how many are selected; the Cleaner accepts one source image. All methods use the same validation, preview, and scan workflow. Invalid selections leave the previous valid selection in place and show an error banner. Clipboard images are stored as application-controlled temporary PNG files with restrictive permissions; clipboard-supplied filenames and paths are never trusted.

### Result presentation

The Scanner shows a privacy summary, Sensitive Data Analysis, a dedicated Location & GPS card, and grouped metadata cards. Metadata sections are collapsible, and each property has its own aligned label/value row with a copy action. Long values open in a read-only plain-text dialog; **Mask values** hides sensitive values from the display, GPS card, search and filter matching, and section copies, and disables the GPS copy, map and lookup actions while active.

### Privacy and network behaviour

- No telemetry, analytics, update checks, or automatic network requests.
- Session counters and recent operations exist in memory only; nothing is persisted.
- Reverse geocoding is **disabled by default**. When enabled in Settings, every lookup still requires a separate confirmation, and only latitude/longitude are sent to OpenStreetMap Nominatim.
- The image, filename, and metadata are never uploaded by the location lookup.
- Unredacted report export requires an explicit confirmation.

Full GUI documentation: [`docs/GUI.md`](docs/GUI.md).

## 9. CLI Commands

| Command | Purpose |
| --- | --- |
| `scan` | Inspect metadata, privacy risk, and container structure. |
| `clean` | Write a sanitized copy using categories or a profile. |
| `plan` | Build, save, preview or execute a reviewed cleaning plan. |
| `verify` | Independently verify an image or a cleaned output. |
| `share-check` | Check metadata for sharing and optionally prepare a verified safe copy. |
| `batch` | Scan or sanitize a directory of images. |
| `report` | Produce a JSON, CSV, or HTML audit report. |
| `preset` | Manage versioned, local named cleaning presets. |
| `info` | Show version, backend, scan modes, profiles, categories, and exit codes. |

Global options accepted before or after the subcommand:

```text
-v, --verbose     additional diagnostic detail
-q, --quiet       suppress informational output (errors still go to stderr)
    --no-color    disable ANSI colors
-V, --version     print the version
```

### Scan

```bash
./venv/bin/python main.py scan photo.jpg
./venv/bin/python main.py scan photo.jpg --deep --detailed
./venv/bin/python main.py scan photo.jpg --full --report scan.html --format html
./venv/bin/python main.py scan photo.jpg --fail-on-risk
```

- `--deep` adds structured XMP/IPTC parsing, raw values, and container analysis.
- `--privacy` performs a privacy-focused deep scan.
- `--full` adds embedded-file extraction (`-ee`) and is the slowest mode.
- `--report PATH --format json|html|csv` writes a report.
- `--redact` (default) masks sensitive values; `--no-redact` is explicit and warns.
- `--fail-on-risk` returns exit code `1` when HIGH or CRITICAL risk is detected.

### Clean

```bash
./venv/bin/python main.py clean photo.jpg --profile maximum --yes
./venv/bin/python main.py clean photo.jpg --profile basic --output private.jpg
./venv/bin/python main.py clean photo.jpg --profile custom --remove gps,author --yes
./venv/bin/python main.py clean photo.jpg --remove gps --output no_gps.jpg --yes
./venv/bin/python main.py clean photo.jpg --preset Travel --output private.jpg --yes
./venv/bin/python main.py clean photo.jpg --profile maximum --dry-run
./venv/bin/python main.py clean photo.jpg --profile maximum --output private.jpg --manifest private.manifest.json --yes
```

The original file is never modified. Cleaning writes to a private temporary copy in the destination directory, validates it, and only then replaces the output atomically. Symlinks and same-file outputs are refused.

`--dry-run` prints the deterministic cleaning plan (fingerprint, planned removals, preserved structures, estimated risk projection) and writes nothing. Execution refuses to proceed if the source file changed after the plan was built, so a preview can never silently run against a different file.

`--manifest PATH` writes a local audit manifest containing SHA-256 digests of the original and cleaned files, the tool version, the privacy ruleset version, the verification state and the effective cleaning scope. Digests establish integrity relative to the recorded bytes; they do **not** prove authenticity, ownership, or the truth of any metadata.

### Plan

```bash
# Build a plan and save it for review without touching the image
./venv/bin/python main.py plan --image photo.jpg --profile maximum \
    --output private.jpg --save private.plan.json

# Execute the reviewed plan (revalidates path, size, mtime and SHA-256 first)
./venv/bin/python main.py plan --execute private.plan.json
```

A saved plan is a versioned JSON document. Loading rejects unknown fields, unsupported schema versions and any content whose fingerprint no longer matches. Before execution the source identity (resolved path, size, modification time and SHA-256) is revalidated, and it is checked again immediately before the first write. The plan cannot execute arbitrary commands; it records only categories, paths, structure descriptions and the source digest. A filesystem race between that final check and the atomic output replacement remains a documented residual limitation.

### Verify

```bash
./venv/bin/python main.py verify photo_clean.jpg --profile maximum
./venv/bin/python main.py verify photo_clean.jpg --original photo.jpg --report verify.json
```

### Share Check

```bash
# Read-only assessment for a planned sharing target
./venv/bin/python main.py share-check photo.jpg --platform whatsapp --mode photo

# Same assessment plus a separately created, independently verified safe copy
./venv/bin/python main.py share-check photo.jpg --platform whatsapp --mode photo \
    --prepare-safe-copy --output-dir ./safe

# Machine-readable output (sensitive values remain masked as [MASKED])
./venv/bin/python main.py share-check photo.jpg --platform telegram --mode file --json
```

Supported platform/mode pairs are WhatsApp (`photo`, `hd`, `document`),
Telegram (`photo`, `file`) and Facebook (`post`, `messenger`).

- The assessment is local and read-only; the image is never modified or
  uploaded. Sensitive values are masked as `[MASKED]` in human and JSON output.
- Every shipped profile currently reports `not measured yet` and makes no
  receiver-exposure prediction. No platform behavior is claimed until a
  `VALID` measured run exists in `experiments/share-check/RESULTS.md`.
- `--prepare-safe-copy` cleans a unique `<name>_safe_copy.<ext>` file with the
  `maximum` profile and verifies it independently. The original is never
  modified. Verification is reported as `VERIFIED CLEAN`, `RESIDUAL RISK` or
  `UNVERIFIED`.
- `--output-dir` is only valid together with `--prepare-safe-copy`.
- Exit codes: `0` verified clean or a read-only assessment; `1` residual risk;
  `2` unverified/failed or invalid input; `3` usage error (unknown platform,
  mode, or flags).

The measurement protocol lives in
[`experiments/share-check/PROTOCOL.md`](experiments/share-check/PROTOCOL.md);
the results table and honesty rules are in
[`experiments/share-check/RESULTS.md`](experiments/share-check/RESULTS.md).

### Report

```bash
./venv/bin/python main.py report photo.jpg --output audit.json
./venv/bin/python main.py report photo.jpg --output audit.html --format html
./venv/bin/python main.py report photo.jpg --output audit.csv --format csv --redact
./venv/bin/python main.py report photo.jpg --output audit.json --cleaned photo_clean.jpg --profile maximum
```

### Preset

Named presets are local, versioned JSON files with strict validation. Imported presets can never execute code, contain unknown fields, or shadow a built-in profile.

```bash
./venv/bin/python main.py preset list
./venv/bin/python main.py preset create Travel --categories gps,date --description "Trip photos"
./venv/bin/python main.py preset show Travel
./venv/bin/python main.py preset export '*' --file metaclean-presets.json
./venv/bin/python main.py preset import --file metaclean-presets.json --overwrite
./venv/bin/python main.py preset delete Travel --yes
```

Presets are addressed in `clean`/`batch` with `--preset NAME` and are mutually exclusive with `--profile`. The store lives in the per-user configuration directory (override with `METACLEAN_PRESETS_PATH` or `METACLEAN_CONFIG_DIR`).

### Info

```bash
./venv/bin/python main.py info
./venv/bin/python main.py info --json
```

### Exit codes

| Code | Meaning |
| --- | --- |
| `0` | Success / verified clean |
| `1` | Warning / partially cleaned / risk threshold reached |
| `2` | Failure / sensitive data remains / invalid input |
| `3` | Usage error |

## 10. Scan Modes

| Mode | Extraction behaviour |
| --- | --- |
| `standard` | Classic extraction: all named tags plus unknown tags. |
| `deep` | Standard extraction plus structured XMP/IPTC parsing, raw numeric values, and container analysis. |
| `privacy` | Deep extraction organised around privacy reporting. |
| `full` | Deep extraction plus embedded-file extraction (`-ee`); most exhaustive and slowest. |

## 11. Cleaning Profiles

| Profile | Removes | Typical use |
| --- | --- | --- |
| `basic` | GPS/textual location, author/creator, comments, copyright | Everyday sharing |
| `location` | GPS and textual location (city, state, country, sublocation) | Location privacy while preserving photo settings |
| `personal` | Author, copyright, comments, unique identifiers | Anonymous publishing with device data retained |
| `maximum` | All supported metadata (EXIF, GPS, IPTC, XMP, MakerNotes, thumbnails, software) | Highest-assurance release |
| `custom` | Exactly the categories supplied with `--remove` | Targeted workflows |

Container, colour-space, and orientation structure required for correct rendering is preserved by `maximum`.

### Category overlap notes

Selective categories intentionally overlap in a few places so that one privacy theme cannot survive under another tag name:

- `gps` removes native GPS fields and textual place names (IPTC City/State/Country, XMP Location/LocationCreated/LocationShown, Keys/drone/Darwin Core coordinates). It does **not** remove `SubjectLocation`/`SubjectArea`, which are image-relative composition data.
- `date` uses `-*Date*=` plus `-*Timestamp*=`/`-*Timecode*=` and therefore also removes GPS and vendor date/timestamp fields. Time fields are enumerated rather than using `-*Time*=`, so `ExposureTime` and shutter-release lag settings are retained.
- `device` uses `-*Software*=` and therefore also removes editing-software identity. `Software`/`ProcessingSoftware` are detected as `software`. `-*Model=` only matches names ending in `Model`, so GeoTIFF `ModelTiePoint`, `ModelTransform`, and `ModelPixelScale` survive.
- `author` and `copyright` use `-*Creator*=`, `-*Owner*=`, and `-*Rights*=`; these intentionally overlap with software identity (`CreatorTool`, `CreatorAppID`) and rights-owner fields so a privacy theme cannot survive under a different namespace.
- `comments` uses `-*Comment*=`, `-*Description=`, `-*Caption*=`, and `-*Keyword*=`; this also removes description-like vendor fields (for example `DeviceSettingDescription`, `SeriesDescription`, and hierarchical keywords), which is broader than EXIF `ImageDescription` by design.
- `gps` coordinate wildcards (`-*Latitude=`, `-*Longitude=`, `-*Coordinates=`) also cover drone, Keys, and Darwin Core geography fields, not just the EXIF GPS IFD.
- `maximum` removes every writable metadata block, then restores colour-space and orientation tags so rendering is unchanged.
- `tests/test_category_coverage.py` audits every writable tag in ExifTool's database against the classifier and the category arguments, not just the documented examples.

### Metadata categories

| Category | Examples |
| --- | --- |
| `gps` | Coordinates, altitude, direction, GPS timestamps, and textual location (city/state/country/sublocation) |
| `date` | Capture, creation, modification, digitization, release, and expiration timestamps |
| `device` | Camera make/model, lens, firmware, serial numbers, host/device IDs |
| `author` | Artist, creator, owner, contact information |
| `copyright` | Copyright notices, rights, usage terms |
| `comments` | Comments, descriptions, titles, headlines, captions, keywords |
| `exif` | Exchangeable Image File Format block |
| `iptc` | IPTC application record |
| `xmp` | XMP packets and structured properties |
| `software` | Software, creator tool, processing history |
| `identifiers` | Document/instance/unique identifiers |
| `thumbnail` | Embedded thumbnails and previews |
| `makernotes` | Vendor-specific MakerNotes |
| `informational` | Structural and colour-management fields |

Detection and removal are kept aligned by `tests/test_category_coverage.py`, which verifies every documented tag against the classifier and every removal argument against ExifTool. Read-only preview representations (`PreviewTIFF`/`PreviewPDF`/`ThumbnailTIFF`) have no writable ExifTool key name; they are detected as `thumbnail` and removed only by a full clean (`maximum`).

## 12. Verification

| Outcome | Meaning | Exit code |
| --- | --- | --- |
| `VERIFIED CLEAN` | No residual sensitive metadata was detected in the inspected structures for the selected profile. | `0` |
| `PARTIALLY CLEANED` | Targeted categories are clean, but residual or unselected sensitive metadata remains. | `1` |
| `SENSITIVE DATA REMAINS` | At least one targeted category still contains detectable metadata. | `2` |
| `VERIFICATION FAILED` | The available backend cannot inspect the relevant structures, or the file is invalid. | `2` |

Legacy statuses (`PASS`, `WARNING`, `INCOMPLETE`, `FAIL`) remain available in reports for compatibility.

The three-state verification result is stricter than the legacy outcome:

| State | Meaning |
| --- | --- |
| `CLEAN` | Every targeted category is clear, the container walk completed, and no unexplained residual risk remains. |
| `RESIDUAL_RISK` | Targeted categories are clear, but the verifier recorded residual risk (for example appended data, uninspected structures, or unselected sensitive metadata). |
| `UNVERIFIED` | The verifier could not complete the check (invalid file, incomplete container walk, unsupported coverage). This never masquerades as clean. |

The verifier builds its own container inventory from the file and does not trust scan-mode or cached results. A plan, report or GUI label only says `CLEAN` when the verifier independently reached that state.

> `VERIFIED CLEAN` covers the inspected metadata structures for the selected profile. It does not attest to pixel content, steganography, or any data outside those structures. The desktop GUI displays `VERIFIED CLEAN` only when the backend returns exactly `VerificationOutcome.VERIFIED_CLEAN`.

## 13. Batch Processing

```bash
# Scan only: no files are written
./venv/bin/python main.py batch ./photos --scan-only --format json --report scan.json

# Sanitize with a profile
./venv/bin/python main.py batch ./raw --output-dir ./clean --profile maximum --recursive --yes

# Skip duplicates and cap the run
./venv/bin/python main.py batch ./raw --output-dir ./clean --skip-duplicates --max-files 500 --yes

# Resume a batch, then opt in to a local-only correlation summary
./venv/bin/python main.py batch ./raw --output-dir ./clean --profile maximum --correlate --yes

# Start fresh, ignoring any previous resume queue
./venv/bin/python main.py batch ./raw --output-dir ./clean --reset-queue --yes
```

Safety behaviour:

- Symbolic links are skipped unless `--follow-symlinks` is explicitly supplied.
- The output directory is excluded from recursive discovery, so a batch cannot re-ingest its own output.
- `--skip-duplicates` hashes file contents with SHA-256 and skips repeats.
- One corrupted file never aborts the batch.
- The input directory may not equal the output directory.
- Batch summaries are redacted by default: rows use positional labels (`image_001`, …) and omit output paths and notes. `--no-redact` is an explicit, confirmed opt-in.
- `Ctrl+C` (or the GUI **Cancel batch** button) requests cooperative cancellation. It is checked **between** files, never mid-write, so every output is either fully committed or absent. Completed results are kept and the remaining files are reported as cancelled, not failed.

### Resume queue

A local, versioned JSON queue records which files completed, keyed by path + size + modification time **and by a job fingerprint** covering operation, profile, categories, scan mode, output directory and the remaining processing options. A scan-only run or a weaker clean therefore cannot suppress a different cleaning job. `--queue PATH` selects a location, `--reset-queue` clears it, and `--no-queue` disables it. Touching or replacing a source file invalidates its entry, so a stale "completed" marker can never suppress real work. Cleaning completions additionally require the recorded output file to still exist. Queue saves are atomic and merged under a short-lived lock so two processes do not overwrite each other's records. A 2.0.1 queue was not job-scoped and is deliberately discarded rather than reused. The queue stores no metadata and performs no network access.

### Batch correlation

`--correlate` prints an opt-in, local-only summary that groups files sharing a device, serial, software, approximate GPS grid or capture timestamp. Values are masked and file members are positionally labelled by default. Correlation is **not** attribution: shared identifiers do not establish ownership or identity.

The desktop Batch Processing page preserves per-file isolation, supports safe cancellation, and reports discovered, processed, failed, skipped, and cancelled counts.

## 14. Reports and Privacy

| Format | Contents |
| --- | --- |
| JSON | Full audit: provenance tags, privacy assessment, file analysis, removal summary, verification and comparison, warnings, limitations, methodology note. |
| CSV | One row per tag with group, category, risk level, type, status, and value. |
| HTML | Self-contained report page with overview stats, sensitive findings, container analysis, cleaning and verification sections. |

- Reports are **redacted by default**, for every format and for both single-image and batch exports. Redaction is an allowlist: only container facts from an explicit structural tag list, tag identity, counts, scores and static explanations are emitted.
- Metadata values, GPS data, absolute paths, filenames (batch rows are labelled `image_001`, …), filesystem timestamps, free-text previews and before/after comparison values are withheld.
- A scrub pass removes any leftover identifier literal plus e-mail addresses, phone numbers and home/temporary-directory paths from free-text fields.
- `--no-redact` exports original values, prints a warning, and asks for confirmation when run on a terminal.
- CSV values are neutralised against spreadsheet formula injection.
- HTML output escapes all metadata-derived values; no external assets or network requests are used.
- JSON export uses an allowlisted encoder for bytes, dates/times, paths, UUIDs, decimals, sets, tuples and enums. Unsupported objects and `NaN`/`Infinity` fail with `JSONEncodingError` rather than being silently stringified.
- Report writes are staged and atomic: a failed export cannot truncate or destroy an existing report.

### Privacy taxonomy and scoring

Each tag is classified into one of five levels:

| Level | Weight per tag | Category cap | Examples |
| --- | --- | --- | --- |
| `CRITICAL` | 35 | 70 | GPS coordinates, direct contact details |
| `HIGH` | 18 | 45 | Author/creator names, serial numbers, unique IDs, embedded previews |
| `MEDIUM` | 7 | 21 | Timestamps, camera make/model, copyright text, comments |
| `LOW` | 2 | 6 | Exposure settings, software fields, generic technical tags |
| `INFORMATIONAL` | 0 | 0 | Dimensions, colour space, container structure, ICC profile |

The overall score is `min(100, sum(capped per-level contributions))`. The report includes the exact arithmetic and the fixed constants used.

**This score is an explanatory heuristic, not a scientifically validated risk metric.** It exists to make the reasoning transparent and reproducible.

## 15. Security and Safety

- **Originals are never modified.** Cleaning operates on a private temporary copy and replaces only the destination.
- **No shell interpolation.** All external commands use argument lists with `--` before paths.
- **No trust in names.** A file's extension and MIME type are verified against magic bytes and the decoded container.
- **No execution of metadata.** Values are treated as data, escaped on output, and never evaluated.
- **Symlinks are refused, not followed.** Scan/clean/verify inputs, clean destinations, batch input/output directories, and report outputs may not be a symbolic link in their final path component. Dangling links are refused too. Batch `--follow-symlinks` is the only explicit opt-in, and it operates on the resolved target, never through the link.
- **Alias-safe destinations.** Identical paths, `..`/relative aliases, hardlinks, and same device/inode outputs are refused, so a "new" output name cannot silently overwrite the input or another alias.
- **Validate before replace.** The destination is untouched until the staged file is a readable image, non-empty, and dimension-compatible. ExifTool failure, truncated output, dimension mismatch, a symlink swap, or a changed destination leaves existing content intact.
- **Identity-checked replacement.** Input, destination, output directory, and temporary file identities are re-checked immediately before the atomic `os.replace`; POSIX builds use `O_NOFOLLOW` for every read and copy.
- **Cleanup is scoped.** Temporary cleanup removes only the private file this run created, never a file that was moved into the temp name.
- **Verification is independent.** Success is never inferred from a zero exit code.
- **Batch isolation.** Symlinks are opt-in, outputs are excluded, duplicates are optional, and failures are per-file.
- **Redaction-first reporting.** Every export is allowlist-redacted unless `redact=False`/`--no-redact` is supplied explicitly; unknown fields are withheld rather than printed.
- **GUI network boundary.** No telemetry, analytics, or automatic network requests. Optional reverse geocoding is disabled by default and requires a separate confirmation for every lookup.

See [`docs/THREAT_MODEL.md`](docs/THREAT_MODEL.md) for the full threat model.

## 16. Supported Formats

- JPEG (`.jpg`, `.jpeg`)
- PNG (`.png`)
- WebP (`.webp`)
- TIFF (`.tif`, `.tiff`)
- BMP (`.bmp`)

Extraction, removal, and verification capabilities vary by format and by whether ExifTool is available. Support for exotic vendor MakerNotes also varies by camera model.

## 17. Testing

```bash
# Core/backend suite
./venv/bin/python -m pytest tests --ignore=tests/gui -q

# Desktop GUI suite (headless)
QT_QPA_PLATFORM=offscreen ./venv/bin/python -m pytest tests/gui -q
```

Run a single module:

```bash
./venv/bin/python -m pytest tests/test_scanner.py -v
./venv/bin/python -m pytest tests/test_profiles.py -v
./venv/bin/python -m pytest tests/test_file_analyzer.py -v
./venv/bin/python -m pytest tests/test_cli.py -v
```

All tests use synthetic images generated during the test run; no sample photo or personal data is required. The adversarial corpus feeds malformed and deterministically mutated containers to the parser and scanner.

The Phase 2 verification results are recorded in
[`docs/REMAINING_WORK_STATUS.md`](docs/REMAINING_WORK_STATUS.md)
with the exact commands and environment. The Windows CI workflow in
`.github/workflows/ci.yml` is configured but its status was not verified in
this environment.

## 18. Limitations

- MetaClean focuses on supported image metadata structures (EXIF, GPS, IPTC, XMP, MakerNotes, ICC, container data).
- It does not detect steganography or arbitrary information encoded in pixel values.
- The Pillow fallback cannot fully inspect IPTC, XMP, or MakerNotes; verification reports `VERIFICATION FAILED` rather than claiming a clean result.
- Removing metadata does not remove sensitive content that is visibly present in the image.
- Redaction withholds metadata values, paths and filenames, but it cannot remove personal information written into pixel content. An unredacted report intentionally contains every original value.
- Privacy scores are heuristics, not validated risk measurements.
- ExifTool support for exotic vendor MakerNotes varies by camera model.
- Symlink protection is strongest on POSIX systems with `O_NOFOLLOW`. On platforms without it, the final-component check is lstat-based and a narrow time-of-check/time-of-use window remains; see [Methodology §5.4](docs/METHODOLOGY.md#54-path-and-symlink-policy-f-06).
- Intermediate directory symlinks (for example a symlinked `/tmp` or home directory) are resolved once so the tool works on ordinary systems. Destructive replacement is still guarded by final-component and identity checks.
- The desktop GUI suite runs on Linux with Qt offscreen. The Windows GUI launcher is included and a Windows CI job is configured, but Windows GUI execution was not verified in this project environment.
- Live reverse-geocoding provider behaviour is not part of the automated test suite; the lookup requires user opt-in and per-request confirmation.
- Batch cancellation is cooperative: the CLI `Ctrl+C` and the GUI **Cancel batch** button stop at the next file boundary, never during an in-progress atomic write.
- Color Mode is shown only when the scan backend actually reports it; it is not guessed from file extensions.

## 19. Project Structure

```text
MetaClean/
├── main.py                     CLI entry point and interactive menu
├── gui_main.py                 Desktop GUI entry point
├── config.py                   Constants, categories, scan modes, structural allowlist
├── requirements.txt
├── requirements-gui.txt        Optional PySide6 desktop dependency
├── install.sh / install.ps1
├── run.sh / run.ps1
├── run-gui.sh / run-gui.ps1    Desktop launchers
├── metaclean_gui/
│   ├── main_window.py          Shell, sidebar, header actions, workflow strip
│   ├── metadata_sections.py    GUI metadata section mapping
│   ├── theme.py                Dark/light design tokens and QSS
│   ├── pages/                  Dashboard, Scanner, Cleaner, Verification, Share Check,
│   │                           Batch, Reports, Settings, About
│   └── widgets/                Cards, metadata view, flow strip, selectors, status
├── modules/
│   ├── exiftool_backend.py     Safe ExifTool invocation and parsing
│   ├── image_validator.py      Magic-byte and decode validation
│   ├── metadata_scanner.py     Exhaustive extraction and categorization
│   ├── privacy_analyzer.py     Five-level taxonomy and scoring
│   ├── file_analyzer.py        Container and consistency analysis
│   ├── sanitizer_profiles.py   Named sanitization profiles
│   ├── metadata_remover.py     Non-destructive cleaning engine
│   ├── comparison.py           Before/after metadata diff
│   ├── metadata_verifier.py    Independent verification and outcomes
│   ├── share_check_profiles.py Share Check measured-profile schema and honesty audit
│   ├── share_check.py          Share Check assessment and safe-copy workflow
│   ├── report_generator.py     JSON, CSV, HTML reports
│   ├── container_inventory.py  Bounded structural walk and coverage
│   ├── cleaning_plan.py        Deterministic plan, stale-plan guard
│   ├── pixel_integrity.py      Exact/lossless/lossy pixel comparison
│   ├── audit_manifest.py       SHA-256 integrity manifest
│   ├── presets.py              Versioned named presets
│   ├── batch_queue.py          Local resume queue
│   ├── batch_correlation.py    Opt-in, local-only correlation summary
│   └── batch_processor.py      Batch orchestration and safety
├── experiments/
│   └── share-check/            Synthetic master, measurement protocol, results table
├── tests/
│   ├── gui/                    Headless PySide6 GUI tests
│   └── ...                     Backend, security, profile and CLI tests
└── docs/
    ├── ARCHITECTURE.md
    ├── THREAT_MODEL.md
    ├── METHODOLOGY.md
    ├── GUI.md
    ├── DEVELOPMENT_PLAN.md
    └── images/                 Application screenshots
```

## 20. Documentation

- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — components, data flow, and design decisions.
- [`docs/THREAT_MODEL.md`](docs/THREAT_MODEL.md) — assets, adversaries, and mitigations.
- [`docs/METHODOLOGY.md`](docs/METHODOLOGY.md) — extraction, taxonomy, scoring, and verification methodology.
- [`docs/GUI.md`](docs/GUI.md) — desktop GUI installation, pages, architecture, security and troubleshooting.
- [`docs/DEVELOPMENT_PLAN.md`](docs/DEVELOPMENT_PLAN.md) — phased delivery record and future work.
- [`CHANGELOG.md`](CHANGELOG.md) — release history.
- [`SECURITY.md`](SECURITY.md) — security policy and reporting.
- [`CONTRIBUTING.md`](CONTRIBUTING.md) — development and testing guide.

## 21. License

MetaClean is released under the MIT License. See the [`LICENSE`](LICENSE) file for the license text.
