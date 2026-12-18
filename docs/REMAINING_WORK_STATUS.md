# MetaClean Review Findings & Implementation Status (F-10 through F-27)

This document tracks the audit, implementation, and test verification status for review findings **F-10 through F-27** in MetaClean 2.0.0.

---

## Executive Summary

| Finding | Area | Description | Status | Test Suite |
| :--- | :--- | :--- | :--- | :--- |
| **F-10** | File Analysis | Structural JPEG/PNG/BMP/WEBP analysis & resource limits | **FIXED** | `tests/test_file_analyzer.py` |
| **F-11** | Reporting | CSV formula injection protection & number preservation | **FIXED** | `tests/test_comparison_report.py` |
| **F-12** | Privacy | Phone number masking in free-text value previews | **FIXED** | `tests/test_privacy_levels.py` |
| **F-13** | Privacy | Contact & personal information (PII) classification | **FIXED** | `tests/test_privacy_levels.py` |
| **F-14** | Privacy | GPS altitude and textual location privacy indicators | **FIXED** | `tests/test_privacy_levels.py` |
| **F-15** | Batch | Accurate batch counters & collision detection | **FIXED** | `tests/test_batch_advanced.py`, `tests/test_batch.py` |
| **F-16** | CLI | Strict error handling & standardized CLI exit codes | **FIXED** | `tests/test_cli.py` |
| **F-17** | Profiles | Custom profile validation (prevent accidental full clean) | **FIXED** | `tests/test_profiles.py` |
| **F-18** | Security | Filesystem safety & restricted output permissions (0o600) | **FIXED** | `tests/test_fs_safety.py` |
| **F-19** | Batch | `--max-files` ceiling enforcement & non-positive rejection | **FIXED** | `tests/test_batch_advanced.py` |
| **F-20** | Remover | Informative warnings on no-op / zero-tag removal | **FIXED** | `tests/test_remover.py` |
| **F-21** | Redaction | Path redaction & structural resource limits | **FIXED** | `tests/test_report_redaction.py` |
| **F-22** | CLI / Library | Library and CLI behavioral consistency | **FIXED** | `tests/test_cli.py`, `main.py` |
| **F-23** | Documentation | Comprehensive user & technical documentation | **FIXED** | `README.md`, `docs/*` |
| **F-24** | Remover | Secure metadata removal & fail-closed execution | **FIXED** | `tests/test_fs_safety.py`, `tests/test_remover.py` |
| **F-25** | Verification | Independent verification consistency & residual allowlist | **FIXED** | `tests/test_verifier.py`, `tests/test_category_coverage.py` |
| **F-26** | Configuration | Single source of truth for scan-mode descriptions | **FIXED** | `config.py`, `main.py` |
| **F-27** | Reporting | Batch and report export consistency (redacted by default) | **FIXED** | `tests/test_comparison_report.py`, `main.py` |

**Historical note:** the F-10..F-27 findings were recorded during the 2.0.0 audit. Historical test counts have been removed; current Phase 2 verification results are recorded in the 2.0.5 section below.

---

## Detailed Finding Audits & Implementation Evidence

### F-10: Structural JPEG/PNG/BMP/WEBP Analysis & Resource Limits
- **Issue**: Structural file analysis previously lacked thorough container boundary checks for BMP and WEBP formats; container size mismatches and trailing bytes were not systematically detected, and recursive parser limits were missing.
- **Implementation**:
  - `modules/file_analyzer.py`: Implemented `_riff_declared_size` for RIFF/WEBP and `_bmp_declared_size` for BMP headers. Added `end_marker_found = True` when container size is fully accounted for. Added dedicated detection and findings for `trailing_data_bmp`, `trailing_data_webp`, `bmp_size_mismatch`, and `webp_size_mismatch`.
  - `config.py`: Enforced structural parser bounds (`STRUCTURE_MAX_SEGMENTS = 10_000`, `STRUCTURE_MAX_CHUNKS = 10_000`, `STRUCTURE_MAX_ENTROPY_SCAN_BYTES = 64 KiB`).
- **Relevant Files**: `modules/file_analyzer.py`, `config.py`
- **Test Evidence**: `tests/test_file_analyzer.py::test_bmp_structure_and_trailing_data`, `tests/test_file_analyzer.py::test_webp_trailing_data_and_size_mismatch`.

---

### F-11: CSV Formula Injection Protection & Number Preservation
- **Issue**: Naive CSV escaping prefixed any value starting with `-` with a quote, corrupting legitimate negative numeric values (e.g. GPS longitude `-122.4194` or UTC offsets), while control characters (newlines, carriage returns) could break CSV structure.
- **Implementation**:
  - `modules/report_generator.py`: Updated `_csv_safe` to inspect the character following a leading minus (`-`). If followed by a digit or period (`.`), it is recognized as a legitimate negative number and left unquoted. Formula injection triggers (`=`, `+`, `@`, and `-` followed by non-digits) are prefixed with a single quote (`'`). Control characters (`ord(ch) < 32`) are stripped.
- **Relevant Files**: `modules/report_generator.py`
- **Test Evidence**: `tests/test_comparison_report.py::test_csv_safe_preserves_negative_numbers_and_strips_controls`.

---

### F-12: Phone Number Masking in Free-Text Previews
- **Issue**: Email addresses in free-text fields were masked, but telephone numbers embedded in comments or contact fields leaked in full.
- **Implementation**:
  - `modules/privacy_analyzer.py`: Added `_PHONE_RE` regular expression and `_mask_phone` helper in `_sanitize_value_preview`. Numbers with 9+ digits are masked to retain only prefix and suffix (e.g. `+1 (555) 123-4567` -> `+1 ***67`). Technical camera numbers (ISO, exposure ratios, dimensions) are guarded and preserved.
- **Relevant Files**: `modules/privacy_analyzer.py`
- **Test Evidence**: `tests/test_privacy_levels.py::test_phone_in_free_text_is_masked`, `tests/test_privacy_levels.py::test_phone_in_contact_tag_is_masked`, `tests/test_privacy_levels.py::test_plain_numbers_are_not_masked_as_phones`.

---

### F-13: Contact & Personal Information (PII) Classification
- **Issue**: `personal_information_detected` only checked for explicit `author` tags, failing to flag free-text comments containing contact details (emails, phone numbers, postal addresses).
- **Implementation**:
  - `modules/privacy_analyzer.py`: `personal_information_detected` now triggers if `category == "author"` OR if any item is `CRITICAL` with contact details detected in free-text previews or address fields.
- **Relevant Files**: `modules/privacy_analyzer.py`
- **Test Evidence**: `tests/test_privacy_levels.py::test_personal_information_detected_for_phone_only`, `tests/test_privacy_levels.py::test_personal_information_detected_for_email_only`, `tests/test_privacy_levels.py::test_personal_information_detected_for_postal_address`.

---

### F-14: GPS Altitude and Textual Location Privacy Indicators
- **Issue**:
  - IPTC City and location tags were categorized as `gps` by the scanner but ignored by `RuleBasedPrivacyAnalyzer.evaluate_tag`, causing `PrivacyReport.gps_detected` to be `False`.
  - `gps_altitude_detected` and `gps_location_text_detected` flags were not properly segregated.
- **Implementation**:
  - `modules/privacy_analyzer.py`:
    - Updated `evaluate_tag` to accept `category` and recognize `_LOCATION_NAMES` (city, state, country, sublocation, etc.) as category `"gps"` (risk level `LOW`, subcategory `"gps_other"`).
    - Updated `analyze_tags` to pass `category=getattr(tag, "category", None)`.
    - Corrected `gps_altitude = any("altitude" in i.tag_name.lower() for i in items)` so non-altitude GPS tags do not falsely trip `gps_altitude_detected`.
    - Added `gps_altitude_detected` and `gps_location_text_detected` to legacy dictionary `analyze()` path.
- **Relevant Files**: `modules/privacy_analyzer.py`
- **Test Evidence**: `tests/test_privacy_levels.py::test_gps_location_text_detected_flag`, `tests/test_privacy_levels.py::test_gps_altitude_detected_flag`, `tests/test_privacy_levels.py::test_gps_latitude_only_flags`, `tests/test_privacy_levels.py::test_legacy_analyze_gps_flags`.

---

### F-15: Batch Counters & Collision Detection
- **Issue**: In `modules/batch_processor.py`, failure paths (e.g. removal failure) omitted `summary.processed_count += 1`, violating the fundamental invariant `processed_count == success_count + failure_count`.
- **Implementation**:
  - `modules/batch_processor.py`: Ensured `summary.processed_count += 1` is executed on every branch (failed removal, unexpected exception, incomplete verification). `summary.failure_count` is incremented for any incomplete or failed verification.
- **Relevant Files**: `modules/batch_processor.py`
- **Test Evidence**: `tests/test_batch_advanced.py::test_processed_equals_success_plus_failure`, `tests/test_batch_advanced.py::test_collision_free_path_increments`.

---

### F-16: Strict Error Handling & CLI Exit Codes
- **Issue**: CLI handlers in `main.py` previously lacked early returns on certain validation errors (unknown profiles, bad directories, invalid category names), risking fall-through or incorrect exit codes.
- **Implementation**:
  - `main.py`: All commands strictly return standard exit codes:
    - `0` (`config.EXIT_SUCCESS`): Success.
    - `1` (`config.EXIT_WARNING`): Warning / partial cleaning / threat found with `--fail-on-risk`.
    - `2` (`config.EXIT_FAIL`): Operation failed / invalid input file.
    - `3` (`config.EXIT_USAGE_ERROR`): CLI usage error, invalid arguments, or unknown profiles.
  - Implemented `_Parser` subclass to raise `SystemExit(config.EXIT_USAGE_ERROR)` on argparse syntax errors.
- **Relevant Files**: `main.py`, `config.py`
- **Test Evidence**: `tests/test_cli.py::test_scan_invalid_file_exits_2`, `tests/test_cli.py::test_scan_fail_on_risk`, `tests/test_cli.py::test_usage_error_exit_code`.

---

### F-17: Custom Profile Validation
- **Issue**: Invoking `--profile custom` without specifying `--remove` silently defaulted to removing `"all"`, effectively performing a full wipe without user awareness.
- **Implementation**:
  - `modules/metadata_remover.py`: `validate_categories` updated with `default_all=False` when validating custom profiles. `clean()` explicitly rejects `profile="custom"` with empty categories, returning `RemovalResult(success=False)`.
  - `main.py`: `handle_clean` and `handle_batch` check for `profile_obj.key == "custom"` and verify that `--remove` was explicitly provided; otherwise they output an error and return `config.EXIT_USAGE_ERROR`.
- **Relevant Files**: `modules/sanitizer_profiles.py`, `modules/metadata_remover.py`, `main.py`
- **Test Evidence**: `tests/test_profiles.py::test_custom_profile_requires_categories`, `tests/test_profiles.py::test_empty_categories_rejected`, `tests/test_profiles.py::test_resolve_profile_errors`.

---

### F-18: Filesystem Safety & Restricted Output Permissions
- **Issue**: Need verification that output images and reports are created with secure permissions and cannot be read by unprivileged users on shared POSIX filesystems.
- **Implementation**:
  - `modules/metadata_remover.py` and `modules/report_generator.py`: Working copies and reports are created via `tempfile.mkstemp`, enforcing `0o600` (read/write by owner only) on POSIX platforms.
  - Refusal of symlinks on input and destination paths prevents link traversal and clobbering attacks.
- **Relevant Files**: `modules/metadata_remover.py`, `modules/report_generator.py`
- **Test Evidence**: `tests/test_fs_safety.py::test_output_and_report_file_permissions`.

---

### F-19: Batch Max-Files Validation & Hard Ceiling
- **Issue**: Non-positive `--max-files` (e.g. `0` or `-5`) caused Python negative-indexing slice truncation, and arbitrarily large inputs lacked a defense-in-depth ceiling.
- **Implementation**:
  - `modules/batch_processor.py`: Explicitly validates `max_files > 0` and enforces `max_files <= config.MAX_BATCH_FILES_CEILING` (5000), raising `ValueError` otherwise. Slicing uses safe forward indexing.
- **Relevant Files**: `modules/batch_processor.py`, `config.py`
- **Test Evidence**: `tests/test_batch_advanced.py::test_max_files_rejects_non_positive`, `tests/test_batch_advanced.py::test_max_files_rejects_above_ceiling`, `tests/test_batch_advanced.py::test_max_files_ceiling_is_respected`.

---

### F-20: No-Op Removal Warnings
- **Issue**: When a user requested selective cleaning (e.g. `--remove gps`) on an image that had no GPS metadata, ExifTool updated 0 tags without indicating to the user that no changes occurred.
- **Implementation**:
  - `modules/metadata_remover.py`: In `_clean_with_exiftool`, if `updated == 0`, adds an explicit warning: `"ExifTool reported that no tags were updated; the requested fields may have already been absent..."`. If `updated is None`, warns that update count could not be confirmed.
- **Relevant Files**: `modules/metadata_remover.py`
- **Test Evidence**: `tests/test_remover.py::test_noop_removal_warns_when_no_tags_updated`.

---

### F-21: Path Redaction & Privacy Report Allowlist
- **Issue**: Reports exported to disk could accidentally leak source usernames, home directories, temporary directories, or sensitive filesystem paths.
- **Implementation**:
  - `modules/report_redaction.py`: Employs a strict allowlist (`SAFE_STRUCTURAL_VALUE_NAMES`, `SAFE_FILESYSTEM_FIELDS`) for redacted reports. Replaces file paths, directory paths, and usernames with `[REDACTED-PATH]` via `_HOME_PATH_RE`.
- **Relevant Files**: `modules/report_redaction.py`, `config.py`
- **Test Evidence**: `tests/test_report_redaction.py`.

---

### F-22: Library / CLI Consistency
- **Issue**: Discrepancies between programmatic library APIs and CLI flag handling regarding profile definitions, scan modes, and exit codes.
- **Implementation**:
  - Unified data structures across library and CLI: `config.SCAN_MODES`, `config.METADATA_CATEGORIES`, and `modules.sanitizer_profiles.PROFILES` serve as shared definitions.
- **Relevant Files**: `main.py`, `config.py`, `modules/sanitizer_profiles.py`
- **Test Evidence**: `tests/test_cli.py::test_info_json_is_machine_readable`, `tests/test_cli.py::test_clean_verify_roundtrip`.

---

### F-23: Comprehensive Documentation
- **Issue**: Documentation needed full alignment with MetaClean 2.0.0 features: profiles, verification outcomes, exit codes, privacy scoring heuristic, and safety mechanisms.
- **Implementation**:
  - Maintained and updated `README.md`, `docs/ARCHITECTURE.md`, `docs/METHODOLOGY.md`, `docs/THREAT_MODEL.md`, and `docs/DEVELOPMENT_PLAN.md`.
- **Relevant Files**: `README.md`, `docs/`

---

### F-24: Security-Sensitive Removal & Parser Safety
- **Issue**: Potential command injection, race conditions, or truncated file installation during metadata stripping.
- **Implementation**:
  - Subprocess calls use argument lists directly (`argv` arrays) without `shell=True`.
  - Staging in `.metaclean-XXXXXX` working copy with atomic `os.replace`.
  - Inode validation before and after cleaning steps ensures files are not swapped mid-process.
  - Fail-closed execution: any validation failure aborts installation and preserves original target.
- **Relevant Files**: `modules/metadata_remover.py`, `modules/exiftool_backend.py`
- **Test Evidence**: `tests/test_fs_safety.py`, `tests/test_remover.py`.

---

### F-25: Independent Verification Consistency & Residual Allowlist
- **Issue**: Re-scanning cleaned images could trigger false positive "dirty" results from essential structural container tags (e.g. Dimensions, ColorSpace, Orientation) or fail to detect selective remnants. Furthermore, `is_structural_tag()` previously allowed any tag whose name appeared in `STRUCTURAL_TAG_ALLOWLIST` regardless of metadata group, risking non-structural tag exemptions (e.g. `IPTC:Orientation`, `XMP:Compression`).
- **Implementation**:
  - `config.py`: Consolidated `STRUCTURAL_GROUPS` into a single authoritative set including EXIF structural groups (`IFD0`, `ExifIFD`, `InteropIFD`, `SubIFD`, `EXIF`). Enforced that structural tag classification requires matching BOTH a recognized structural group and an allowed tag name, preventing non-structural tags in unrelated groups from being classified as structural.
  - `modules/comparison.py`: Aligned structural remaining checks with `config.is_structural_tag(tag.group, tag.name)`, eliminating erroneous exemptions for arbitrary derived tags (such as `Composite:GPSPosition`).
  - `modules/metadata_verifier.py`: Verification re-reads the output independently and checks targeted categories against `STRUCTURAL_TAG_ALLOWLIST` and `is_structural_tag`. Non-targeted categories are accurately reported as preserved rather than failed.
- **Relevant Files**: `config.py`, `modules/comparison.py`, `modules/metadata_verifier.py`
- **Test Evidence**: `tests/test_verifier.py`, `tests/test_category_coverage.py`, `tests/test_comparison_report.py`.

---

### F-26: Single Source of Truth for Scan-Mode Descriptions
- **Issue**: Scan mode descriptions were duplicated with conflicting wording between CLI help, interactive menu, and documentation.
- **Implementation**:
  - `config.py`: `SCAN_MODE_DESCRIPTIONS` defines the canonical description for `"standard"`, `"deep"`, `"privacy"`, and `"full"`.
  - `main.py`: `_add_scan_mode_flags()` and `handle_info()` read directly from `config.SCAN_MODE_DESCRIPTIONS`.
- **Relevant Files**: `config.py`, `main.py`
- **Test Evidence**: `tests/test_cli.py::test_help_exits_zero`, `tests/test_cli.py::test_info_json_is_machine_readable`.

---

### F-27: Batch & Report Export Consistency
- **Issue**: Discrepancies between single-file and batch report exports in redaction defaults and schema fields.
- **Implementation**:
  - `modules/report_generator.py`: `export_batch_report` defaults to `redact=True`. Both single-file and batch exporters support `json`, `csv`, and `html` with consistent redaction allowlists and injection protection.
- **Relevant Files**: `modules/report_generator.py`, `main.py`
- **Test Evidence**: `tests/test_comparison_report.py::test_batch_exports_json_csv_html`, `tests/test_comparison_report.py::test_export_report_dispatch_and_errors`.

---

## 2.0.5 — Correctness release

This release fixes correctness and honesty issues without expanding scope or
changing supported formats, profiles, categories or security boundaries.

- **Full-clean semantics**: full cleaning is triggered only by an explicit
  signal — a reviewed plan marked full-clean, `"all"` in the category list, or
  a profile resolving to `["all"]`. Explicitly selecting all 13 removable
  categories stays selective and reports preserved structures.
- **GUI preset verification**: Verification and report preparation resolve
  `preset:` profile categories instead of ignoring them.
- **Batch accounting**: residual-risk results are warnings only (not successes),
  the processed-count identity includes warnings, batch verification receives
  the requested scan mode, the CLI exits with `EXIT_WARNING` when warnings
  exist, and the GUI presents residual-risk rows as **Needs review**. Residual
  entries remain non-completed in the schema-v2 resume queue; summary output
  uses `warnings` (and GUI summary adds `incomplete`) without a duplicate
  `needs_review` key.
- **Recursive batch layout**: recursive batches mirror the relative input
  directory under the output directory, non-recursive batches remain flat,
  collision suffixes stay in the destination subdirectory, and paths that would
  escape the input root are refused.
- **Honest scan summary**: incomplete/fallback inspections no longer claim the
  image is clean; complete inspections distinguish zero embedded tags from
  informational/structural/unclassified tags with the reported tag count.
- **Masked GPS and search**: **Mask values** masks GPS coordinates, raw fields
  and geocoded details, disables GPS copy/map/lookup actions, and excludes
  masked sensitive values from metadata search and filters while labels remain
  searchable.
- **Release truth**: application/GUI/geocoding version metadata is `2.0.5`,
  CHANGELOG dates record only repository-evidenced dates, and the 2.0.0 entry
  lists only files evidenced by commit `0b62d5e`.
- **Windows CI**: the Windows CI workflow is configured but its status was not
  verified in this environment.

### Phase 2 verification results

- **Core/backend suite:** `PYTHONDONTWRITEBYTECODE=1 ./venv/bin/python -m pytest -p no:cacheprovider -q -rs tests --ignore=tests/gui`
  — **465 passed, 0 failed, 0 skipped**.
- **Desktop GUI suite (headless):** `QT_QPA_PLATFORM=offscreen PYTHONDONTWRITEBYTECODE=1 ./venv/bin/python -m pytest -p no:cacheprovider -q -rs tests/gui`
  — **142 passed, 0 failed, 0 skipped**.
- **Total:** **607 passed**.

Environment: Linux 7.0.0-44-generic x86_64 (glibc 2.39), Python 3.12.3, Pillow 13.0.0, PySide6 6.12.1, ExifTool 12.76.

Windows execution (CLI and GUI) was not run in this environment; the
configured Windows CI workflow status remains unverified.

---

## 2.0.1 — Verification-integrity milestone

This addendum records work completed after the F-10..F-27 review. It is not a
claim that every audit hypothesis was reproduced; the audit reports were not
available in the repository during this work.

- **Container inventory**: `modules/container_inventory.py` adds a bounded,
  read-only walk of JPEG/PNG/WebP/TIFF/BMP with structure offsets,
  classifications, CRC validation, truncation handling, unknown structures and
  trailing-data classification (`padding`, `unknown`, `appended`).
- **Three-state verification**: `VerificationState` (`CLEAN`, `RESIDUAL RISK`,
  `UNVERIFIED`) is additive; the legacy `VerificationOutcome` remains for
  compatibility. The verifier always builds its own inventory rather than
  trusting the scan mode.
- **Cleaning plan**: `modules/cleaning_plan.py` provides one deterministic plan
  used by `clean --dry-run`, execution category resolution and the GUI preview.
- **Pixel integrity**: `modules/pixel_integrity.py` compares decoded pixels
  (`EXACT`, `LOSSLESS`, `LOSSY`, `UNAVAILABLE`) frame by frame, including
  animated WebP and multi-page TIFF.
- **Privacy taxonomy**: person/face region data and explicit URLs are now
  classified; `PrivacyReport.ruleset_version` records the taxonomy version.
- **Tests**: historical milestone test counts were not re-run in the Phase 2
  verification and are not reproduced here. Windows GUI was not executed in
  this environment.

### 2.0.1 completion pass

- **Batch cancellation**: `BatchProcessor.process_batch` accepts a
  `threading.Event` checked only between files. Atomic output writes are never
  interrupted. CLI maps `SIGINT` to the event; the GUI exposes **Cancel batch**.
- **Local resume queue**: `modules/batch_queue.py` is a versioned, atomic,
  metadata-free JSON queue keyed by path + size + mtime (superseded in 2.0.2 by
  job-scoped schema v2). Stale entries are invalidated when a file changes.
- **Named presets**: `modules/presets.py` provides strict, versioned validation,
  atomic storage, import/export, and refuses built-in profile shadowing. CLI
  `preset` subcommand and a Settings-page editor are wired.
- **Batch correlation**: `modules/batch_correlation.py` produces an in-memory,
  redacted-by-default summary of shared device/serial/software/GPS/timestamp
  values. Opt-in via `batch --correlate`; explicitly labelled as correlation,
  not attribution.
- **Audit manifest**: `modules/audit_manifest.py` records SHA-256 digests of the
  original, cleaned and report files plus tool/ruleset versions, state and scope.
  It states that digests do not prove authenticity or ownership.
- **Thumbnails and coverage**: `ContainerInventory.coverage()` reports per-frame
  and per-page coverage; incomplete walks are never upgraded to complete.
  Thumbnail structures are surfaced in reports.
- **Deterministic projection**: the cleaning plan now includes a labelled risk
  projection and a source-version identity (`size + mtime + SHA-256`); execution
  refuses a stale plan.
- **Pixel integrity**: adds ICC profile, orientation and animation-timing
  preservation checks alongside RGB/alpha comparison.
- **Differential reports**: comparison adds container changes and thumbnail
  counts without removing existing keys.
- **Adversarial corpus**: `tests/test_adversarial_corpus.py` feeds malformed and
  deterministically mutated containers to the inspector and scanner.
- **CI**: `.github/workflows/ci.yml` runs Linux and Windows non-GUI tests plus
  offscreen Linux GUI tests.

## 2.0.4 — UI/UX refinement pass

This pass implements the verified findings from the independent 2.0.3 UI/UX
review without changing backend behaviour or security boundaries.

- **Navigation**: sidebar labels now describe their actual destinations
  (**Batch Processing** and **Reports**), active state is verified for every
  entry, and the cleaning group uses the existing chevron icons instead of text
  glyphs.
- **Feedback**: a completed operation is reported once in the OperationBar; its
  detailed context stays in the inline page banner. Toasts are reserved for a
  warning raised while another operation still owns the progress area.
- **Cleaner workflow**: selecting a source starts one analysis pass, builds the
  deterministic cleaning plan, and displays it before execution. **Clean** is
  disabled until a current plan exists; source, output, profile and category
  changes invalidate it. Execution revalidates the plan against the current
  source identity and never bypasses backend TOCTOU checks.
- **Scanner modes**: short mode summaries replace the long inline paragraph;
  complete descriptions are available in tooltips. The saved default mode is
  restored, validated with a safe fallback, and persisted when changed.
- **Image input**: one shared validation path supplies consistent, actionable
  messages for missing paths, directories, unsupported formats, size limits and
  unreadable files. Scanner duplicate validation was removed; backend checks
  remain authoritative.
- **Themes**: light-theme text, accent, muted and focus colours were adjusted to
  meet WCAG AA contrast for normal text while preserving the warm identity. The
  dark theme's muted (`faint`) token was raised to a readable contrast without
  changing the rest of its palette.
- **Dashboard and paths**: the duplicate session-summary card was removed in
  favour of the four stat cards. Long paths elide in the middle with a tooltip
  and copy action; file operations always receive the complete path.
- **Batch cancellation**: final feedback distinguishes succeeded, failed,
  skipped and not-started files from the backend counters and explains that
  cancellation occurs between files.
- **Batch verification honesty**: per-file rows now distinguish **Verified
  clean**, **Needs review**, **Failed**, **Scanned** and **Skipped** directly
  from the backend outcome. Failed and review-needed rows sort first, and the
  final banner only claims success when every applicable cleaned output was
  independently verified clean.
- **Stale results (H7)**: changing a scan mode, profile or cleaning option keeps
  the previous result visible but labels it **Results from previous settings**
  with an explicit re-run action. A new operation or a different source clears
  it. Stale report previews cannot be exported until regenerated.
- **Clipboard transparency (H2)**: a pasted image shows a persistent notice and
  a **Clipboard image — pixels only** source label, explaining that a pasted
  copy cannot reveal the original file's hidden metadata and offering a
  **Choose original file** action.
- **Clipboard data safety (H3)**: clipboard imports are never suggested as
  cleaning or report output locations; outputs default to Pictures, Downloads,
  Documents or home. Cleanup only removes MetaClean's own `clipboard-*.png`
  regular files, never outputs, unrelated files or symlinks.
- **Contrast, focus and risk colour (H5/H6)**: light and dark muted text meet
  AA contrast; buttons, navigation, checkboxes and tables show a theme-aware
  keyboard focus ring; risk progress bars are coloured by severity.
- **Accessibility**: the theme toggle has a meaningful accessible name, dynamic
  tooltip and `Ctrl+Shift+T` shortcut. The workflow strip is labelled and
  styled as informational, and it is hidden on Settings and About where it does
  not apply.

### Second audit pass (complete Claude findings)

The follow-up audit re-checked every original finding against the code. These
additional items were implemented in this pass:

- **M1 scanner honesty**: a scan that rejects every file now shows an error
  (not a green success) and reports scanned/rejected/unreadable counts. Mixed
  results show a warning.
- **M6 partial multi-select**: one invalid file no longer rejects the whole
  selection; valid files are kept and rejected files are listed by name.
- **M7 cooperative cancel**: multi-file scans and batches can be stopped from
  the status-bar **Cancel** button, always between files, keeping completed
  work. A single clean is described as non-cancellable because it is one atomic
  write.
- **M8 semantic colours**: warning moved to a distinct amber/orange hue so it
  no longer reads as the gold brand colour; brand, info, success, warning,
  error and risk colours are all distinct.
- **M9 workflow states**: the three-step strip marks the current step and
  completed steps rather than rendering every step identically.
- **M10 accessibility**: badges expose their status text to assistive tech;
  verification, report and batch controls gained accessible names.
- **M14 findings list**: a bounded list with a **Show all findings** expander
  replaces the fixed inner scrollbar.
- **L1 status bar**: the last outcome (and its severity) stays visible after a
  failure instead of flashing green “Ready”.
- **L4 plain language**: “backend”, “fail closed” and allowlist jargon in
  About/Settings was replaced with plain explanations.
- **L5 report preview**: the HTML preview follows the active theme; the JSON
  preview is monospace.
- **L6 remembered folder**: file dialogs reopen in the last-used folder, stored
  safely (folder only) and validated before use.
- **L7 typography**: all text is at least 9pt, including security warnings.
- **L8 distinct icons**: warning (triangle) and error (octagon) banners differ in
  shape and accessible description, not just colour.
- **L11 shortcut hints**: header actions and primary buttons advertise their
  shortcuts in tooltips.
- **L12 GPS**: a single clear default coordinate string replaces two bare
  decimals; raw values stay in the details section.
- **H8 responsiveness**: preview decoding is debounced during resizing and
  reuses the cached thumbnail.
- **M5 next actions**: the Cleaner offers **Verify output**, **Create report**,
  **Clean another image** and **Open output folder**, carrying paths forward.
- **Deferred**: `metadata_view.py` remains a single large module. It was not
  split in this pass because the file owns intertwined signals, filtering and
  selection state; a mechanical split would add regression risk without user
  benefit. This is tracked as deliberate deferred work.
- **Version**: application and GUI version bumped to `2.0.4`.
- **Tests**: the full non-GUI and GUI suites pass on Linux after this pass.
  Windows GUI was not executed locally.
- **Screenshots**: genuine 2.0.4 captures were generated for Dashboard, Scanner,
  Privacy Cleaner, Batch Processing, Reports and Settings, and the existing
  Scanner/Reports captures were refreshed.

## 2.0.3 — GUI input consolidation and status clarity

This pass consolidates image selection in the desktop application and separates
cleaning execution from independent verification. Backend behaviour, CLI
commands, profiles, categories, scan modes, report formats and existing pages
are unchanged.

- **Unified input**: `metaclean_gui/widgets/image_input.py` provides one area
  for choose-device, clipboard-image paste, drag and drop, manual path and
  removal. The Metadata Scanner and Privacy Cleaner use it; the Scanner keeps
  multi-image selection with an explicit count.
- **No duplicate controls**: the Scanner and Cleaner no longer render separate
  Open/Paste rows, a second manual-path row, empty-state input CTAs, or page
  header input actions. Each page has one input area and one primary action.
- **Non-destructive validation**: an invalid path, unsupported extension or
  unreadable file leaves the previous valid selection intact and reports the
  reason in the page banner.
- **Cleaner result clarity**: the result header reports cleaning execution with
  a neutral `CLEANING SUCCEEDED`/`CLEANING FAILED` badge. Independent
  verification is presented separately; only an exact `VERIFIED CLEAN` outcome
  receives the green badge and success banner. Partial and remaining-data
  outcomes stay `NOT VERIFIED CLEAN`.
- **Version**: application and GUI version bumped to `2.0.3`.
- **Tests**: see the 2.0.5 section for the current Phase 2 verification;
  earlier milestone counts were not re-run there. Windows GUI was not executed
  locally.

## 2.0.2 — Independent-audit remediation

This pass resolves the confirmed findings from the independent 2.0.1 audit. It
is additive and leaves all existing commands, profiles, categories, scan modes
and report formats intact.

- **Job-scoped queue (schema v2)**: `modules/batch_queue.py` now stores a
  fingerprint per job covering operation, profile, categories, scan mode, output
  directory, overwrite/recursive/symlink/duplicate options and `max_files`.
  Scan-only and weaker-profile completions cannot suppress a different cleaning
  job. Cleaning completions require the recorded output to still exist. Saves
  are atomic and merged under a lock; malformed documents are rejected and the
  unscoped 2.0.1 schema is deliberately discarded.
- **Queue accounting**: queue-skipped files are no longer counted as processed,
  and an all-skipped batch returns a non-zero exit code instead of reporting
  success.
- **Pixel integrity**: `modules/pixel_integrity.py` compares the declared frame
  count, adds `TRUNCATED`, and records how many frames were actually compared.
  A change or frame-count difference beyond the old 64-frame cap is no longer
  reported as `EXACT`; `Every frame` is only claimed when complete.
- **Residual-risk semantics**: permitted trailing padding is separated from
  residual risk (`describe_permitted_padding` / `informational_notes`) and no
  longer appears in residual reasons.
- **Correlation redaction**: `modules/batch_correlation.py` now fully redacts
  values, retaining only length, instead of leaking the last two characters.
- **Preset import limits**: `modules/presets.py` enforces a 1 MiB file limit and
  a 1000-preset count limit, and refuses symlinked import sources.
- **Image decode limits**: `modules/image_validator.py` centralises
  `decode_limits()`; `modules/file_analyzer.py` enforces the configured byte
  ceiling and applies the same decode guard instead of opening arbitrary files.
- **Container coverage**: JFXX embedded thumbnails are inventoried as privacy
  structures; TIFF offset/byte-count arrays use a documented bound and record a
  coverage error instead of silently truncating at 512 entries.
- **Output sanitisation**: `modules/safe_display.py` escapes terminal control
  characters and bounds display length. CLI metadata values, warnings,
  limitations, status reasons and error text, plus GUI metadata previews and
  diagnostics, pass through it. Reports remain escaped/redacted separately.
- **Cleaning-plan contract**: `modules/cleaning_plan.py` gains a versioned,
  self-describing document, strict `from_dict`/`load_plan` validation, atomic
  `save_plan`, and fingerprint verification. The new `plan` command builds,
  saves and executes a reviewed plan after revalidating resolved path, size,
  mtime and SHA-256, both before display and immediately before the first write.
  A filesystem race between the final check and the atomic replacement is a
  documented residual limitation, not a silent guarantee.
- **Limits and counters**: batch `processed_count` excludes queue skips; the
  remaining counters retain their existing meanings.
- **Documentation**: README, CHANGELOG, ARCHITECTURE, METHODOLOGY, ROADMAP and
  this file were updated to describe the implemented behaviour rather than the
  older 64-frame/global-queue behaviour.
- **Tests**: see the 2.0.5 section for the current Phase 2 verification; the historical count for this pass was not re-run.
