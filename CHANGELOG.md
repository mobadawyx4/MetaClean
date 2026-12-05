# Changelog

All notable changes to MetaClean are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/) and the project uses semantic
versioning.

## [2.0.3] — Unreleased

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

## [2.0.2] — Unreleased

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

- Windows execution was not available in the development environment; Windows
  coverage is provided by CI.
- macOS is out of scope.
- A filesystem race between the final source-identity check and the atomic
  output replacement remains possible; the window is small and documented.
- Pixel comparison remains bounded to `MAX_FRAMES = 64`; larger inputs return
  `TRUNCATED` rather than an unsupported completeness claim.

## [2.0.1]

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
- Linux and Windows CI workflow plus offscreen Linux GUI tests.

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

- Windows execution was not available in the development environment; Windows
  coverage is provided by the CI configuration and a manual checklist.
- macOS is out of scope.
- Cooperative cancellation stops between files, not mid-file.
