# Security Policy

## Scope

MetaClean is a **local** image metadata inspection and sanitization tool. It
does not require network access, contains no telemetry, and never uploads images
or metadata. The security model focuses on:

- safely parsing untrusted image containers;
- never overwriting or corrupting the original image;
- refusing to claim a cleaned file is verified when inspection was incomplete;
- protecting generated reports from injection and accidental sensitive-data
  disclosure.

## Supported versions

| Version | Supported |
| --- | --- |
| 2.0.x | Yes |
| < 2.0 | Best effort |

## Reporting a vulnerability

Please report suspected vulnerabilities privately to the maintainers rather than
opening a public issue. Include:

- the MetaClean version (`python main.py --version`);
- the operating system and Python version;
- the affected command or GUI page;
- a minimal reproducer (a crafted image is ideal);
- the observed and expected behaviour.

Do **not** attach real personal photos or real metadata. Synthetic or scrubbed
samples are preferred.

## Design guarantees

- The original file is never modified. Cleaning writes to a private temporary
  copy and replaces the output atomically.
- Symlinks and same-file outputs are refused.
- Reports are redacted by default; unredacted export is explicit and confirmed.
- CSV exports neutralise spreadsheet formula injection; HTML escapes
  metadata-derived values.
- A verification result is only reported as `CLEAN` when the verifier completes
  its independent container walk. Incomplete coverage is `UNVERIFIED`.
- Preset, queue and manifest writes are atomic and versioned; malformed
  documents are rejected rather than silently trusted.

## Out of scope

- Detecting steganographic payloads in pixel data.
- Proving image authenticity, ownership, or authorship.
- Metadata that is not exposed by the available backend (Pillow or ExifTool).
- macOS-specific behaviour.
