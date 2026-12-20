# MetaClean Share Check — Measured Results (Phase 1)

**No platform behavior is claimed until measured.**

This file is intentionally empty of results. Add rows only after a valid run
from [`PROTOCOL.md`](PROTOCOL.md) has been completed and compared with
`compare.py`. Do not pre-fill expected or guessed values.

## Measurements

| Run ID | Date | Platform | Mode / setting | App version | Quality toggle | Original received filename | Saved as | Status | Report | Notes |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |

_No measurements recorded yet._

## Planned run checklist (all unmeasured)

This checklist is only a tracker for the runs defined in `PROTOCOL.md`; it
contains no predictions or results.

| Run ID | Platform | Mode / setting | Status |
| --- | --- | --- | --- |
| `control-01` | Local (no platform) | `unchanged-control` | UNMEASURED |
| `wa-photo-01` | WhatsApp | `photo` | UNMEASURED |
| `wa-hd-01` | WhatsApp | `hd-photo` | UNMEASURED |
| `wa-doc-01` | WhatsApp | `document` | UNMEASURED |
| `tg-photo-01` | Telegram | `photo` | UNMEASURED |
| `tg-file-01` | Telegram | `file` | UNMEASURED |
| `fb-post-01` | Facebook | `post` | UNMEASURED |
| `fb-msg-01` | Facebook Messenger | `messenger-photo` | UNMEASURED |

## Invalid / redone attempts

Record any `INVALID` attempt here (reason: screenshot, re-saved download,
wrong file, edited/captioned send, etc.) and redo it. Invalid attempts must
never be used for Phase 2 profiles.

| Run ID | Date | Reason invalid | Redone? |
| --- | --- | --- | --- |

## Phase 2 profile-encoding gate

- Phase 2 may encode a platform/mode profile **only** from a row above with
  status `VALID`, citing its run ID and measurement date.
- Any platform/mode combination without a valid measured row must display
  **“not measured yet”** and must never be guessed.
- Metadata stripped by a platform cannot be recovered from the received copy.
- Phase 2 profile **encoding** begins only after Mohamed supplies the measured
  runs and approves encoding them. How the application is built does not relax
  this rule: profiles stay `not measured yet` until the runs exist.
