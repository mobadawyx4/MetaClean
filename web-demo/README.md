# MetaClean Web Demo

A free, static, 100% client-side browser demo of MetaClean. No build step, no
server code, no uploads, no analytics, and no external runtime requests.

Live site: <https://mobadawyx4.github.io/MetaClean/>

## Run locally

Serve this folder over HTTP (browsers block ES modules on `file://`):

```bash
python3 -m http.server 8123 --directory web-demo
# then open http://127.0.0.1:8123/
```

The page uses only relative URLs so it works from the `/MetaClean/` GitHub
Pages subpath.

## Test

```bash
node --test web-demo/tests/*.test.mjs
```

## What it does

1. Reads one JPEG, PNG or WebP image (max 25 MB) entirely in the browser.
2. Parses EXIF/GPS with vendored `exifr` 7.1.3, plus PNG text/eXIf chunks,
   WebP EXIF/XMP chunks and JPEG comment segments.
3. Groups tags into GPS/location, identity/author, device, timestamps,
   descriptive and other, masking sensitive values as `[MASKED]` until the
   explicit **Show values** switch is enabled.
4. Shows a simplified additive risk score (0–100, capped) with a clear
   disclaimer that it is not the desktop ruleset.
5. Re-encodes the image through canvas (JPEG 0.92, PNG lossless, WebP 0.92),
   re-parses the output with the same web parser, and reports
   **Verified clean**, **Residual tags found**, or **Could not verify**. Only a
   verified-clean result auto-downloads; otherwise the user must explicitly
   choose **Download anyway**. The original file is never modified.

See the page's "Web Demo limits" card and the root `README.md` for the honest
scope. Third-party notices are in `NOTICE.md`; the synthetic sample and its
generator are documented in `samples/README.md`.
