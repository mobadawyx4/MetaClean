# Contributing to MetaClean

Thank you for improving MetaClean. The project values correctness and honesty
over feature volume: it is better to report `UNVERIFIED` than to claim a clean
result the verifier cannot prove.

## Development setup

```bash
python -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
# optional desktop interface
python -m venv venv
venv/bin/python -m pip install -r requirements.txt -r requirements-gui.txt
```

ExifTool is an external system package. The Pillow fallback still scans, but
selective cleaning and accurate verification require ExifTool.

## Running tests

```bash
# Non-GUI suite
.venv/bin/python -m pytest tests --ignore=tests/gui -q

# GUI suite (Linux, offscreen)
QT_QPA_PLATFORM=offscreen venv/bin/python -m pytest tests/gui -q
```

## Coding guidelines

- Keep modules small and focused; prefer a dedicated module over growing an
  existing one.
- Add type hints and docstrings to public functions and dataclasses.
- Parse defensively: malformed input must be recorded as an error, not allowed to
  crash or be silently trusted.
- Never weaken a verification check to make a test pass.
- Do not swallow parse failures.
- Write atomic writes as temp file + `os.replace` in the destination directory.
- Do not add network access or telemetry.
- Preserve backwards compatibility for CLI flags, report keys, profiles and
  categories.

## Adding a new metadata category or rule

1. Update `config.METADATA_CATEGORIES` and the classifier.
2. Bump `RISK_RULESET_VERSION` if the user-visible taxonomy or weights change.
3. Add coverage tests and, where relevant, an adversarial fixture.
4. Update `README.md` and `docs/METHODOLOGY.md`.

## Pull requests

- Keep changes uncommitted locally unless you are explicitly publishing them.
- Include a short description of the problem, the fix, and the regression test.
- Run the non-GUI suite before opening a pull request; run the GUI suite when the
  change touches the desktop interface.
