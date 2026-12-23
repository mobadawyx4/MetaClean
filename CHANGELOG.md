# Changelog

All notable changes to MetaClean are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/) and the project uses semantic
versioning.

## [Unreleased]

### Added

- **Share Check** (local, read-only pre-share assessment):
  - `modules/share_check_profiles.py` defines versioned platform/mode profiles
    (WhatsApp photo/HD photo/document, Telegram photo/file, Facebook
    post/Messenger photo) plus an honesty guard that validates every claim
    against `VALID` rows in `experiments/share-check/RESULTS.md` and the
    generated `compare.py` reports. Every shipped profile currently reports
    `not measured yet` and makes no category claims.
  - `modules/share_check.py` assesses an image locally, reports sensitive
    categories with values masked as `[MASKED]`, emits the exact unmeasured
    verdict without predicting platform behavior, and prepares a separate
    `maximum`-profile safe copy that is independently verified and reported as
    `VERIFIED CLEAN`, `RESIDUAL RISK` or `UNVERIFIED`. The original is never
    modified.
  - `main.py share-check` CLI command with human and `--json` output,
    `--platform`/`--mode`, optional `--prepare-safe-copy` and `--output-dir`,
    and stable exit codes (`0` clean/read-only, `1` residual risk,
    `2` unverified/failed, `3` usage error).
  - Desktop GUI **Share Check** page (`Ctrl+5`, later pages shift to
    `Ctrl+6`–`Ctrl+9`) with platform/mode selectors, masked findings,
    plain-language verdict, and a verified safe-copy result card.
  - Share Check measurement kit under `experiments/share-check/`
    (synthetic 4000×3000 master, `PROTOCOL.md`, empty `RESULTS.md`,
    `compare.py`) and tests covering profile honesty, assessment variants,
    safe-copy paths, CLI output/exit codes and GUI behavior.
- **MetaClean Web Demo** (`web-demo/` and `.github/workflows/pages.yml`):
  - Free, static, 100% client-side browser demo published to GitHub Pages at
    `https://mobadawyx4.github.io/MetaClean/` with no uploads, analytics, or
    external runtime requests and a restrictive Content-Security-Policy.
  - Supports JPEG/PNG/WebP single files up to 25 MB, shows metadata grouped by
    category with sensitive values masked (`[MASKED]`) by default behind an
    explicit "Show values" toggle, and displays a clearly labelled simplified
    risk heuristic with disclaimer.
  - "Download cleaned copy" re-encodes via canvas, re-parses the output with
    the same web parser, and reports verified clean, residual tags, or could
    not verify before/with any download; the original is never modified.
  - Bundled synthetic sample with fictional metadata, vendored exifr 7.1.3
    (MIT, notice in `web-demo/NOTICE.md`), Node `node:test` unit tests, and a
    GitHub Pages workflow triggered by `web-demo/**` changes or manual
    dispatch.

### Changed

- The Dashboard now provides a compact drag-and-drop card that reuses the
  shared image-input validation; valid drops open the Metadata Scanner with
  the files loaded, and invalid drops are rejected with the same feedback as
  drops on the Scanner page.
- Dashboard workflow wording now uses actionable steps: "Scan an image",
  "Clean or verify", and "Review results".
- The Dashboard header now presents "Scan image" as the primary action and
  "Clean image" as secondary, matching the workflow order.
- Removed the duplicated "Offline by default · opt-in lookup" label from the
  sidebar footer; the operation bar remains the single visible status.

## [2.0.5] — 2026-12-20

This is a correctness release. It fixes cases where cleaning, verification,
batch reporting, scan summaries, and masked GUI views could overstate or leak
results. Existing CLI commands, profiles, categories, scan modes, formats and
security boundaries are otherwise unchanged.

### Fixed

- Full-clean semantics now require an explicit signal: a reviewed plan marked
  full-clean, `"all"` in the category list, or a profile resolving to `["all"]`.
  Explicitly selecting all 13 removable categories remains a selective clean
  and reports preserved structures instead of claiming a full clean.
- GUI Verification and report preparation now resolve `preset:` profile
  categories before verifying, instead of ignoring preset category targets.
- Batch verification now uses the requested scan mode.
- Batch residual-risk results are counted as warnings, not successes:
  `processed_count == success_count + warning_count + failure_count`, the CLI
  exits with `EXIT_WARNING` when warnings exist, and the GUI labels
  residual-risk rows `Needs review`. Residual entries are recorded as
  non-completed in the schema-v2 resume queue so they are not skipped on resume;
  batch summary output reports `warnings` and `incomplete` without a duplicate
  `needs_review` key.
- Recursive batch runs preserve the input directory layout under the output
  directory; non-recursive runs remain flat, collision suffixes stay inside the
  destination subdirectory, and paths that would escape the input root are
  refused.
- Scan summaries no longer claim "Image is clean" when inspection was
  incomplete or when only informational, structural or unclassified tags were
  found. The summary now distinguishes incomplete inspection, a genuinely empty
  metadata result, and informational-only results with the reported tag count.
- **Mask values** now also masks GPS coordinates, raw GPS fields and geocoded
  location details, and disables GPS copy, open-map and lookup actions. Masked
  sensitive values are excluded from metadata search and table filtering while
  labels and names remain searchable; active filters are re-applied when
  masking changes.
- Version bumped to `2.0.5`.

### Tests

- Added regression coverage for explicit full-clean semantics, GUI preset
  verification and report targets, batch residual-risk accounting and
  scan-mode propagation, recursive batch layout safety, honest scan-summary
  wording, GPS-card masking and action blocking, masked search exclusion, and
  release metadata.

### Documentation

- Release metadata updated to `2.0.5`; changelog dates record only those
  evidenced by repository history, and a 2.0.0 entry records the files
  evidenced by commit `0b62d5e`.
- README, GUI documentation and roadmap claims were reconciled with the current
  code, including test counts from the Phase 2 verification run and the
  unverified status of the Windows CI workflow.

## [2.0.4] — 2026-12-06

This release refines the desktop experience identified by the independent UI/UX
review. The CLI, backend behaviour, supported formats, profiles, categories,
scan-mode semantics, cleaning plans, verification, reports and security
protections are unchanged.

### Fixed

- A scan that rejects every selected file no longer reports success. The
  Scanner shows accurate scanned, rejected and unreadable counts, and the
  status bar reports an error or warning — never a green check — when nothing
  could be read.
- One invalid file in a multi-file selection no longer discards the whole
  selection: valid files are kept and the skipped files are listed.
- The status bar no longer flashes a green “Ready” after a failure. The last
  meaningful outcome stays visible until the next operation starts.
- Warning and error banners now use distinct icons (triangle vs. octagon) and
  accessible descriptions, so severity never relies on colour alone.
- Workflow steps mark the current step and completed steps instead of looking
  identical.
- Cleaner results offer real next steps: **Verify output** (opens Verification
  with the output and original), **Create report**, **Clean another image** and
  **Open output folder**.
- The report HTML preview follows the active light/dark theme, and the JSON
  preview uses a monospace font.
- File dialogs reopen in the last-used folder, remembered safely across
  sessions (only the folder path is stored, and it is validated before use).
- GPS data shows one unambiguous default coordinate string; raw latitude,
  longitude and formatted values stay in the expandable details.
- Typography was lifted to a consistent 9pt minimum so security warnings and
  finding details are no longer rendered in tiny text.
- Brand and warning colours were separated into distinct hues; every semantic
  status colour (brand, info, success, warning, error, and low/medium/high/
  critical risk) is now visually distinct.
- Sensitive findings use a bounded list with a **Show all findings** expander
  instead of a fixed inner scrollbar that fought the page scroll.
- Preview decoding is debounced during window resizing so a resize drag never
  queues a decode per pixel.
- Single- and batch-scans expose a cooperative **Cancel** in the status bar
  that stops after the current file and keeps completed work. A single clean is
  one atomic write and cannot be cancelled part-way; the UI now says so.
- Internal jargon in the About and Settings copy (“backend”, “fail closed”,
  allowlist) was replaced with plain-language explanations.
- Sidebar labels now match their destinations: **Batch Processing** replaces
  “Protection” and **Reports** replaces “Performance”. The cleaning group uses
  real chevron icons from the existing icon set instead of text glyphs.
- Duplicate feedback channels are gone. A finished operation is reported once
  in the OperationBar, while the page keeps its detailed inline banner. A
  transient toast is only used when a warning arrives while another operation
  is still running.
- The Privacy Cleaner analyzes the selected source automatically, shows the
  deterministic cleaning plan before execution, disables **Clean** until a
  current plan exists, and explains why execution is unavailable. Plans are
  invalidated when the source, output, profile or categories change, and stale
  plans are rechecked against source identity before any write.
- The Scanner uses short mode summaries with full descriptions in tooltips, and
  restores the user's saved default scan mode instead of always starting at the
  first entry. Changing the mode is persisted.
- Image-input validation now produces one clear, actionable error per problem.
  The Scanner reuses the shared validation instead of maintaining a duplicate
  copy; backend validation remains authoritative.
- Batch cancellation feedback distinguishes succeeded, failed, skipped and
  not-started files using the backend counters, and states that cancellation
  happens between files.
- Batch results no longer describe merely processed files as verified. The
  per-file table distinguishes **Verified clean**, **Needs review**, **Failed**,
  **Scanned** and **Skipped**, and lists failed and review-needed rows first.
  The summary banner only reports success when every applicable cleaned output
  was independently verified clean.
- Changing a scan mode, profile or cleaning option no longer silently discards
  the previous result. Results stay visible but are labelled **Results from
  previous settings**, with an explicit re-run action; a new operation or a
  different source clears them. Report previews in this state cannot be
  exported until regenerated.
- Pasting an image now shows a persistent notice and a **Clipboard image —
  pixels only** source label. MetaClean states that a pasted copy cannot reveal
  the original file's hidden metadata and offers a **Choose original file**
  action instead of implying that a clipboard scan covers the original.
- Clipboard imports are never suggested as cleaning or report output locations;
  cleaned copies and reports default to Pictures, Downloads, Documents or the
  home folder. Temporary-clipboard cleanup only removes MetaClean's own
  `clipboard-*.png` regular files, never user outputs, unrelated files or
  symlinks.
- Light-theme text, accents, muted labels and focus states were retuned for
  WCAG AA contrast while keeping the existing warm identity. The dark theme's
  muted text was raised to a readable contrast level without changing its
  palette.
- Keyboard focus is now visible on buttons, navigation, checkboxes and tables
  through a theme-aware focus ring instead of relying on the platform default.
- Risk progress bars are colour-coded by severity (critical, high, medium, low,
  informational) instead of using one accent colour.
- The Dashboard no longer repeats session totals in a second summary card; the
  four stat cards are the single source of truth.
- Long output paths elide in the middle, keep the full path in the tooltip and
  provide a copy action without truncating the path used for file operations.
- The workflow strip is marked and styled as informational rather than
  interactive, and the theme toggle has an accessible name, dynamic tooltip and
  `Ctrl+Shift+T` shortcut.
- Background task threads stop even when the GUI thread is waiting for them
  during shutdown, preventing a close-time deadlock and stale modal dialog.

### Tests

- Added focused regression coverage for navigation labels, theme-toggle
  accessibility, single-channel feedback, informational workflow steps,
  dashboard de-duplication, automatic cleaner plan generation and stale-plan
  refusal, scan-mode persistence, batch cancellation wording, elided path
  copying, stale-result preservation with re-run actions, mixed batch outcome
  classification and review-first ordering, clipboard limitation messaging, and
  clipboard cleanup that cannot delete user outputs, unrelated files or
  symlinks. Existing tests were extended, not removed or weakened.

### Documentation

- Captured genuine 2.0.4 screenshots of the Dashboard, Scanner, Privacy Cleaner,
  Batch Processing, Reports and Settings from the running application, and
  refreshed the existing Scanner and Reports captures so their navigation
  reflects the corrected sidebar labels. README and `docs/GUI.md` reference the
  new images.

## [2.0.3] — 2026-12-05

This release is a focused GUI consolidation and status-clarity pass. It keeps
the CLI, backend, profiles, categories, scan modes, report formats and every
existing page unchanged.

### Added

- One reusable image-input component for the Metadata Scanner and Privacy
  Cleaner: choose from device, paste clipboard pixels, drag and drop, type or
  paste a path, and remove the current selection in a single area.
- Multi-image selection on the Scanner with an explicit selected-count label
  and one scan action for the whole selection.
- Accessible names and tooltips on the shared input controls.

### Changed

- Scanner and Cleaner no longer show duplicate Open/Paste buttons or a separate
  manual-path row beside the selector.
- The Cleaner result header now reports cleaning execution separately from
  independent verification. Execution success is a neutral
  `CLEANING SUCCEEDED` badge; only an exact `VERIFIED CLEAN` backend outcome
  gets the green verification badge.
- Invalid paths, unsupported formats and unreadable files keep the previous
  valid selection instead of silently replacing it.
- Version bumped to `2.0.3`.

### Tests

- Added unified-input, multi-image, removal, validation-failure and
  execution-versus-verification presentation tests. Existing scanner, cleaner,
  drop, paste, manual-path and verification coverage was extended rather than
  removed.

## [2.0.2] — date not recorded in repository history

This release remediates the confirmed findings from the independent 2.0.1 audit.
It is additive: existing CLI commands, profiles, categories, scan modes, report
formats and GUI pages keep working.

### Added

- `plan` CLI command: build and save a versioned cleaning-plan document, then
  execute the reviewed plan with `--execute`. Loading is strict (unknown fields,
  schema versions and fingerprint mismatches are rejected) and the source
  identity (resolved path, size, mtime, SHA-256) is revalidated before display
  and immediately before the first write.
- `modules/safe_display.py`: terminal control-character escaping and bounded
  display helpers, applied at CLI and GUI output boundaries.
- `PixelIntegrity.TRUNCATED` and `frames_compared`/`complete` fields, so partial
  comparisons can never be reported as `EXACT`.
- `describe_permitted_padding` and `informational_notes`, separating permitted
  trailing zero padding from residual risk.
- JFXX embedded-thumbnail inventory entries.
- Preset import limits (1 MiB, 1000 entries) plus symlink refusal.
- Regression tests for every fixed finding (job scoping, counters, pixel
  integrity, sanitisation, parsing limits, plan serialization).

### Changed

- Batch queue schema bumped to v2: records are scoped to a job fingerprint
  covering operation, profile, categories, scan mode, output directory and the
  remaining options. The unscoped 2.0.1 schema is deliberately discarded.
- Queue saves are atomic, lock-merged, size-bounded and symlink-refused.
- Queue-skipped files no longer increment `processed_count`; an all-skipped
  batch exits non-zero.
- TIFF offset/byte-count arrays use a documented bound and record a coverage
  error rather than silently truncating at 512 entries.
- File analysis enforces the configured byte ceiling and the shared Pillow
  decode guard.
- Documentation reflects the actual frame bound, queue semantics and plan
  contract; stale test counts were corrected.
- Version bumped to `2.0.2`.

### Security

- Correlation summaries fully redact values (length only), not just the suffix.
- Displayed metadata, diagnostics and warnings can no longer emit raw ANSI
  control sequences.
- Cleaning plans are data-only documents and cannot execute commands.
- A plan whose source changed after review is refused.

### Known limitations

- Windows execution was not available in the development environment; a
  Windows CI workflow is configured, but its results were not verified there.
- macOS is out of scope.
- A filesystem race between the final source-identity check and the atomic
  output replacement remains possible; the window is small and documented.
- Pixel comparison remains bounded to `MAX_FRAMES = 64`; larger inputs return
  `TRUNCATED` rather than an unsupported completeness claim.

## [2.0.1] — date not recorded in repository history

This release is a verification-integrity and hardening pass. It is additive:
existing CLI commands, profiles, categories, report formats and the GUI keep
working.

### Added

- `modules/container_inventory.py`: bounded, read-only structural walk of JPEG,
  PNG, WebP, TIFF and BMP, including CRC validation, unknown/suspicious
  structures, truncation handling, trailing-data classification, TIFF IFD
  traversal and frame/page counts.
- Three-state verification (`CLEAN`, `RESIDUAL_RISK`, `UNVERIFIED`) alongside the
  legacy `VerificationOutcome`. The verifier builds its own inventory and never
  trusts a scan mode or cached result.
- `modules/cleaning_plan.py`: deterministic cleaning plan with a plan
  fingerprint, source-version identity and stale-plan refusal. Used by
  `clean --dry-run` and the GUI preview.
- `modules/pixel_integrity.py`: frame-by-frame pixel comparison (`EXACT`,
  `LOSSLESS`, `LOSSY`, `UNAVAILABLE`) including RGB, alpha, ICC profile,
  orientation and animation timing.
- Cooperative batch cancellation (`threading.Event`) checked only between files;
  atomic writes are never interrupted.
- `modules/batch_queue.py`: local, versioned, atomic resume queue keyed by path +
  size + modification time. Stores no metadata and performs no network access.
- `modules/presets.py` and the `preset` CLI command: versioned named presets with
  strict validation, atomic storage, import/export and built-in protection.
- `modules/batch_correlation.py` and `batch --correlate`: opt-in, local-only,
  redacted-by-default summary of shared device/serial/software/GPS/timestamp
  values. Correlation is explicitly not attribution.
- `modules/audit_manifest.py` and `clean --manifest`: SHA-256 digests of original,
  cleaned and report files with tool/ruleset versions and verification state.
- Versioned privacy taxonomy: person/region and URL classification plus
  `ruleset_version`.
- Adversarial synthetic corpus and deterministic bounded fuzzing tests.
- CI workflow configuration for Linux and Windows plus offscreen Linux GUI
  tests (workflow status not verified locally).

### Changed

- Version bumped to `2.0.1`.
- Batch summaries and reports include verification state, container coverage,
  thumbnail counts and correlation-safe fields.
- Differential reports add container changes and thumbnail counts without
  removing existing keys.

### Security

- Verification never upgrades incomplete or unsupported coverage to clean.
- Queue, preset and manifest writes are atomic (temp file + `os.replace`).
- Preset import rejects unknown fields and cannot execute code or shadow a
  built-in profile.
- Malformed containers are recorded as errors rather than silently trusted.

### Known limitations

- Windows execution was not available in the development environment; a
  Windows CI workflow and manual checklist are configured, but their results
  were not verified there.
- macOS is out of scope.
- Cooperative cancellation stops between files, not mid-file.

## [2.0.0] — 2026-11-18

Commit `0b62d5e` ("Release MetaClean 2.0.0: complete metadata scanning,
sanitization, verification, and reporting") records this release. The commit
added the modules, documentation and test suites listed below and updated the
existing core, tests and README; no repository changelog entry for 2.0.0
existed before this one.

### Added

- Modules: `modules/exiftool_backend.py`, `modules/file_analyzer.py`,
  `modules/json_encoder.py`, `modules/comparison.py`, `modules/metadata_types.py`,
  `modules/report_redaction.py`, `modules/sanitizer_profiles.py`.
- Documentation: `docs/ARCHITECTURE.md`, `docs/DEVELOPMENT_PLAN.md`,
  `docs/METHODOLOGY.md`, `docs/REMAINING_WORK_STATUS.md`,
  `docs/THREAT_MODEL.md`.
- Test suites: `tests/test_batch_advanced.py`,
  `tests/test_category_coverage.py`, `tests/test_cli.py`,
  `tests/test_comparison_report.py`, `tests/test_file_analyzer.py`,
  `tests/test_fs_safety.py`, `tests/test_json_encoder.py`,
  `tests/test_orientation.py`, `tests/test_privacy_levels.py`,
  `tests/test_profiles.py`, `tests/test_report_redaction.py`.

### Changed

- Updated `README.md`, `config.py`, `main.py`,
  `modules/batch_processor.py`, `modules/image_validator.py`,
  `modules/metadata_remover.py`, `modules/metadata_scanner.py`,
  `modules/metadata_verifier.py`, `modules/privacy_analyzer.py`,
  `modules/report_generator.py`, `tests/conftest.py`, `tests/test_batch.py`,
  `tests/test_remover.py`, `tests/test_scanner.py` and
  `tests/test_verifier.py`.
