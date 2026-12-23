# Web Demo synthetic sample

`synthetic-demo.jpg` is a small bundled test image (960×720 JPEG, 78,816 bytes)
with a visible **"SYNTHETIC SAMPLE — NOT A REAL PHOTOGRAPH"** label and
fictional metadata:

| Field | Fictional value |
| --- | --- |
| Camera make / model | `AcmeCam` / `AcmeCam X100 Pro` |
| Author / owner | `Alice Example` |
| Email (XMP CreatorContactInfo) | `alice@example.com` |
| Serial number | `SYNTHETIC-0001` |
| GPS | `0.0005, 0.0005` near 0,0 (altitude 12.5 m) |
| Capture time | `2026:01:02 03:04:05` |
| City / country | `Example City` / `Exampleland` |

No real photograph, personal data or personal path is included.

## How it was made

The sample was generated from scratch with
[`../tools/make_sample.py`](../tools/make_sample.py), which draws the synthetic
image with Pillow and writes the fictional EXIF/IPTC/XMP/GPS values with
ExifTool, then verifies the expected values are present with ExifTool:

```bash
python3 web-demo/tools/make_sample.py
```

Requirements: Python 3 with Pillow and `exiftool` on `PATH`. The script only
writes inside `web-demo/samples/`.

To keep the page's Content-Security-Policy at `connect-src 'none'`, the same
JPEG bytes are also embedded as base64 in `sample-data.js`, so the
"Try the synthetic sample" button can build a local `File`/`Blob` without a
`fetch()` request. `web-demo/tests/sample.test.mjs` asserts that the base64
mirror is byte-identical to `synthetic-demo.jpg`.

- JPEG SHA-256:
  `c604c2bfbb826912d43f8a49dfb846b45b4401437a82e5158790959038b018b3`
- Verified with ExifTool and with the vendored `exifr` parser via
  `node --test web-demo/tests/*.test.mjs`.
