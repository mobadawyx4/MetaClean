# MetaClean Roadmap

This roadmap maps the current MetaClean 2.0.5 codebase against the long-term
product direction. It is evidence-based: every status below cites the module or
file that implements (or fails to implement) the capability.

Scope is deliberately unchanged: **image metadata and privacy only**. This
roadmap does not add PDF/Office/audio/video handling, cloud uploads, telemetry,
or AI-for-marketing.

- Original audit baseline: `8425a07` (branch `main`); status refreshed for
  MetaClean 2.0.5.
- Test baseline: Phase 2 verification results are recorded in
  [`README.md` §17](../README.md#17-testing) and
  [`REMAINING_WORK_STATUS.md`](REMAINING_WORK_STATUS.md) with the exact
  commands and environment.
- Platform baseline: Linux with Qt offscreen in Phase 2. The repository
  configures Windows CI jobs, but their status was not verified; macOS is not
  supported.

## Status legend

| Status | Meaning |
| --- | --- |
| **Implemented** | Present, wired end-to-end, and covered by tests. |
| **Partially implemented** | Core exists, but a material part of the capability is missing. |
| **Missing** | No implementation in the repository. |
| **Requires improvement** | Exists but has known correctness, safety, or UX gaps. |
| **Tested on Linux** | Executed in this environment. |
| **Tested on Windows** | Not applicable / not executed here. |
| **Not yet verified** | Implemented but not exercised on the target platform or corpus. |

---

## 1. Feature classification

### 1.1 Cleaning, comparison, and preview

| Capability | Status | Evidence | Gap |
| --- | --- | --- | --- |
| Non-destructive cleaning | **Implemented** | `modules/metadata_remover.py` (`_create_temp_file`, `_validate_working_copy`, `_install_validated_output`); `main.py clean`; `metaclean_gui/pages/cleaner.py` | — |
| Independent verification | **Implemented** | `modules/metadata_verifier.py` (`verify`, `_decide_outcome`); `main.py verify`; GUI Verification page | — |
| Before/after comparison | **Implemented** | `modules/comparison.py`; `metadata_verifier.verify(original_path=...)`; CLI `verify --original`; `metaclean_gui/pages/verification.py`; report integration in `report_generator.py` | — |
| Cleaning preview (read-only "what will be removed") | **Implemented (2.0.2)** | `modules/cleaning_plan.py`; `clean --dry-run`; `plan --image ... --save`; `plan --execute`; GUI Cleaner preview; `tests/test_cleaning_plan.py`, `tests/test_cli.py` | Plan describes categories/structures rather than per-tag byte estimates |
| Saved presets / user profiles | **Implemented (2.0.1)** | `modules/presets.py`; CLI `preset` command; GUI Settings preset editor; preset selection in Scanner/Cleaner/Batch/Verification paths via `preset:` profile keys | Presets store a name, description and cleaning categories only; they do not bundle scan mode or report format |
| Undo / restore last clean | **Missing** | Cleaning writes a new file; originals are preserved | No managed restore point or operation journal |

### 1.2 Detection, risk, and recommendations

| Capability | Status | Evidence | Gap |
| --- | --- | --- | --- |
| EXIF/GPS/IPTC/XMP/MakerNotes/ICC extraction | **Implemented** | `modules/metadata_scanner.py`, `modules/exiftool_backend.py`, `config.py` | Coverage depends on ExifTool; undocumented vendor MakerNotes remain a residual risk |
| Five-level privacy taxonomy + score | **Implemented** | `modules/privacy_analyzer.py`; documented in `docs/METHODOLOGY.md §3` | Heuristic, not empirically validated; no rule versioning |
| Contact/PII detection and value masking | **Implemented** | `modules/privacy_analyzer.py`; `docs/METHODOLOGY.md §3.2` | Email/phone patterns only; no broader PII classes |
| Deep container / consistency analysis | **Implemented** | `modules/file_analyzer.py` (`CONFIRMED`/`SUSPICIOUS`/`INFORMATIONAL`) | No entropy/structure map, no per-segment table, no steganography (out of scope) |
| Actionable recommendations | **Partially implemented** | `privacy_analyzer` emits per-finding `recommendation`/`explanation`; GUI shows them in Scanner | No ranked remediation plan, no "clean this profile to reach score X" projection, no rule version surfaced |
| Labeled real-world corpus evaluation | **Missing** | Tests use synthetic fixtures (`tests/conftest.py`) | No benchmark of precision/recall against real camera/phone files |
| Rule versioning / explainability version stamp | **Implemented (2.0.1)** | `RISK_RULESET_VERSION` in `modules/privacy_analyzer.py`; `ruleset_version` carried in `PrivacyReport`, reports and audit manifests | No published rule changelog yet; score drift is traceable by version but changes are not yet enumerated |

### 1.3 Batch, queue, and automation

| Capability | Status | Evidence | Gap |
| --- | --- | --- | --- |
| Batch scan/clean | **Implemented** | `modules/batch_processor.py`; `main.py batch`; `metaclean_gui/pages/batch.py`; `tests/test_batch*.py` | — |
| Duplicate skipping, symlink policy, output exclusion | **Implemented** | `modules/batch_processor.py`; `tests/test_fs_safety.py` | — |
| Progress reporting | **Implemented** | `metaclean_gui/workers.py` (`progress`, `file_progress`); CLI prints progress | — |
| Job queue (persistent, resumable) | **Implemented (2.0.2)** | `modules/batch_queue.py`; CLI `--queue`/`--reset-queue`/`--no-queue`; GUI **Resume completed files** | Resume after crash; no scheduler; completions are job-scoped |
| Mid-file cancellation | **Partial (2.0.1)** | Cooperative `threading.Event` checked between files in `modules/batch_processor.py`; CLI `Ctrl+C`; GUI **Cancel batch** | Stops at file boundaries, never mid-atomic-write |
| Folder watcher / auto-process | **Missing** | No filesystem-watcher dependency or code | — |

### 1.4 Reports and history

| Capability | Status | Evidence | Gap |
| --- | --- | --- | --- |
| JSON / CSV / HTML reports | **Implemented** | `modules/report_generator.py`; `modules/report_redaction.py`; `modules/json_encoder.py`; CLI `report`/`--format`; GUI Reports | — |
| Redaction-by-default + CSV/HTML injection defense | **Implemented** | `modules/report_redaction.py`, `report_generator.py`; `tests/test_comparison_report.py` | — |
| Batch summaries | **Implemented** | `modules/batch_processor.py`; `export_batch_report` | — |
| Advanced report formats | **Partially implemented** | JSON/CSV/HTML only | No PDF, SARIF, signed/attestable report, custom templates, or machine-readable schema/version field |
| Local operation history | **Missing** | `metaclean_gui/settings.py` and `metaclean_gui/session.py` intentionally persist nothing | No opt-in local history, no audit trail across sessions |
| Report diff across runs | **Missing** | `modules/comparison.py` compares two images, not two report files | — |

### 1.5 Platform, packaging, and extensibility

| Capability | Status | Evidence | Gap |
| --- | --- | --- | --- |
| Linux CLI + GUI | **Implemented / Tested on Linux** | `install.sh`, `run.sh`, `run-gui.sh`; core and headless GUI suites pass in the Phase 2 Linux environment (see README §17) | — |
| Windows CLI/GUI | **Partially implemented / Not yet verified** | `install.ps1`, `run.ps1`, `run-gui.ps1`; Windows-aware paths in `modules/image_validator.py`; Windows CI jobs configured in `.github/workflows/ci.yml` | Windows CI workflow results were not verified in this environment; no GUI verification here; no packaged installer |
| macOS support | **Missing** | No scripts, no CI, no documented prerequisites | — |
| Dependency management | **Partially implemented** | `requirements.txt` (`pillow>=10`), `requirements-gui.txt` (`PySide6-Essentials>=6.8,<7`) | No lockfile, no hash pinning, no reproducible build |
| Distribution / packaging | **Partially implemented** | Shell/PowerShell installers; `gui_main.py` entry point | No PyPI package, PyInstaller/NSIS bundle, signed binaries, auto-update, or release artifacts |
| Plugin architecture | **Missing** | Modules are directly imported by `main.py` and `metaclean_gui/services.py` | No registration hooks for analyzers, profiles, or report renderers |
| Public API surface | **Missing** | No `__all__`, no versioned library entry point, no documented Python API | Third parties cannot embed MetaClean safely |

### 1.6 Security hardening and documentation

| Capability | Status | Evidence | Gap |
| --- | --- | --- | --- |
| Originals never modified; atomic replace | **Implemented** | `modules/metadata_remover.py`; `docs/METHODOLOGY.md §5.3` | — |
| Symlink / hardlink / same-file refusal | **Implemented** | `modules/image_validator.py`, `metadata_remover.py`; `tests/test_fs_safety.py` | Residual TOCTOU on platforms without `O_NOFOLLOW` |
| Untrusted-value handling (no eval/shell) | **Implemented** | `modules/exiftool_backend.py`; `docs/THREAT_MODEL.md §5` | — |
| Resource limits | **Implemented** | `config.py` (`MAX_FILE_SIZE_BYTES`, `MAX_IMAGE_PIXELS`, `SUBPROCESS_TIMEOUT_SECONDS`, `MAX_BATCH_FILES`) | No pre-flight free-disk check (`docs/THREAT_MODEL.md §9`) |
| Dependency / binary integrity | **Missing** | ExifTool is discovered on `PATH`; dependencies are lower-bounded | No signature/hash verification of ExifTool, no SBOM, no dependency audit in CI |
| Fuzzing / adversarial corpus | **Partially implemented (2.0.1)** | `tests/test_adversarial_corpus.py` deterministic malformed and mutated container corpus; bounded fuzzing tests | No coverage-guided fuzz targets for parser, container analyzer, or report encoders |
| Documentation set | **Implemented** | `README.md`, `docs/ARCHITECTURE.md`, `METHODOLOGY.md`, `THREAT_MODEL.md`, `GUI.md`, `DEVELOPMENT_PLAN.md`, `REMAINING_WORK_STATUS.md`, `CHANGELOG.md`, `CONTRIBUTING.md`, `SECURITY.md` | No CI status badges; Windows CI results unverified |
| Release management | **Partially implemented** | Git tags/releases and `CHANGELOG.md` exist in history | No automated release notes, no reproducible signed artifacts, and historical 2.0.1/2.0.2 dates are not recorded in repository history |

---

## 2. Recommended implementation sequence

Ordered by user value, risk reduction, and dependency. Each milestone is
independently shippable.

### Milestone 1 — Truthful baseline and cross-platform proof (highest priority)

1. Test counts in `README.md`, this roadmap and `REMAINING_WORK_STATUS.md`
   are limited to the Phase 2 verification run (exact command and environment
   stated there); historical unverified counts were removed.
2. `.github/workflows/ci.yml` configures Ubuntu and Windows test jobs plus
   separate Linux and Windows offscreen GUI jobs.
3. The Windows CI workflow results were not verified in this environment;
   Windows GUI execution remains unverified. macOS is declared unsupported.
4. `CHANGELOG.md`, `SECURITY.md` and `CONTRIBUTING.md` exist; release metadata
   is version-consistent at `2.0.5`.

**Remaining exit criterion:** confirm a green CI run on every supported
platform and record the result.

### Milestone 2 — Cleaning preview and undo-safe workflow

1. Add a backend dry-run: given a file + profile/categories, return the exact
   tags that would be removed, estimated bytes, and the projected post-clean
   risk score. Reuse `metadata_scanner` + `privacy_analyzer` + `sanitizer_profiles`.
2. Expose it in the GUI Cleaner page (replace the current sensitive-count
   preview with a per-tag preview) and as `clean --dry-run` in the CLI.
3. Add a managed restore point/journal (opt-in) so a clean step is reversible.

**Exit criteria:** user sees a per-tag before/after projection before writing.

### Milestone 3 — Saved presets and reproducible scanning

1. Persist named custom profiles (categories + scan mode + report format) in a
   local, versioned JSON store with import/export.
2. Add CLI `--preset` and GUI preset management.
3. Stamp a taxonomy/rules version into every report.

**Exit criteria:** a user can define, name, reuse, and share a profile; reports
record the rule version used.

### Milestone 4 — Automation: queue, cancellation, watcher

1. Add a cooperative cancellation token to `batch_processor` and scan/clean
   workers (check between files, never mid-atomic-replace).
2. Add a persistent job queue with resume-after-crash.
3. Add an opt-in folder watcher that enqueues new images (never auto-cleans by
   default; requires explicit profile).

**Exit criteria:** batch work can be cancelled/resumed; watcher is off by default.

### Milestone 5 — Advanced reporting and local history

1. Add a versioned JSON report schema and a report-to-report diff.
2. Add optional PDF/SARIF export and signed report manifests (hash of report +
   inputs) for audit trails.
3. Add opt-in, local-only operation history (redacted by default, clearable).

**Exit criteria:** reports are diffable, schema-versioned, and optionally signed;
history is opt-in and purgeable.

### Milestone 6 — Extensibility and distribution

1. Introduce a small plugin registry for analyzers, profiles, and report
   renderers (no network, no dynamic code execution from untrusted sources).
2. Publish a documented Python API surface.
3. Add PyInstaller/NSIS packaging and signed release artifacts; pin dependencies
   with hashes.

**Exit criteria:** third-party extensions load through a documented interface;
release artifacts are reproducible and signed.

---

## 3. Architectural changes required

| Change | Why | Where |
| --- | --- | --- |
| Extract a `MetaCleanService` facade | CLI and GUI both instantiate modules directly; a facade gives one stable API for plugins, tests, and future front ends | New `modules/service.py`; refactor `main.py`, `metaclean_gui/services.py` |
| Add a rule/taxonomy version constant | Reports cannot currently explain score drift across releases | `modules/privacy_analyzer.py`, `config.py`, report builders |
| Add a dry-run/plan object | Preview and undo need a first-class "planned removal" model | `modules/metadata_remover.py` or new `modules/cleaning_plan.py` |
| Add cooperative cancellation | **Done (2.0.1)**: cancellation between files, atomic writes never interrupted | `modules/batch_processor.py`, `metaclean_gui/workers.py` |
| Add a local persistence layer (opt-in) | Presets, queue, and history need durable storage with a privacy boundary | New `modules/local_store.py`; keep GUI `QSettings` for UI only |
| Split `config.py` static taxonomy | 497-line config mixes runtime, taxonomy, and limits; rule versioning and plugin overrides need separation | New `modules/taxonomy.py` / `modules/settings.py` |
| Plugin registry with allowlist | Extension points must not become an arbitrary-code path | New `modules/plugins.py` |

## 4. Security workstream (parallel, non-negotiable)

1. Add fuzz targets for `exiftool_backend` parsing, `file_analyzer` container
   parsing, `json_encoder`, and CSV/HTML rendering.
2. Add dependency pinning + `pip-audit`/OSV scan to CI; document ExifTool
   integrity expectations.
3. Add a pre-flight free-disk check for batch runs.
4. Re-verify the Windows TOCTOU path (`O_NOFOLLOW` absent) and document the
   residual window; consider `openat`/`renameat2`-style hardening where possible.
5. Build a labelled real-world corpus (camera/phone/editor outputs) for
   precision/recall and differential before/after testing.

## 5. Testing requirements per milestone

| Milestone | Required tests |
| --- | --- |
| 1 | CI matrix green; GUI smoke on each OS; docs-claim check |
| 2 | Dry-run unit tests (exact tag set), property test (preview == actual removal), GUI preview tests |
| 3 | Preset round-trip/import-export tests; report version-stamp assertion |
| 4 | Cancellation tests (no partial install), queue resume test, watcher idempotency test |
| 5 | Schema validation, report-diff golden tests, signature verification test, history purge test |
| 6 | Plugin loading/allowlist tests, API contract tests, packaged-artifact smoke test |

## 6. Explicit non-goals (unchanged)

- PDF, Office, audio, or video metadata.
- Cloud upload, sync, telemetry, or accounts.
- AI-generated marketing copy or model-based risk scoring presented as fact.
- Steganography or pixel-content analysis.
- Guaranteeing that a cleaned image is safe to publish in every context.
