#!/usr/bin/env python3
"""Generate the MetaClean Web Demo synthetic sample image.

Creates ``web-demo/samples/synthetic-demo.jpg`` — a small (960x720) image with
visible "SYNTHETIC SAMPLE" labelling and *fictional* EXIF/IPTC/XMP/GPS values —
then writes ``web-demo/samples/sample-data.js`` embedding the same bytes as
base64 so the demo can load it without any runtime network request
(``connect-src 'none'``).

All writes stay inside ``web-demo/samples/``. Requires Pillow and exiftool.
"""

from __future__ import annotations

import base64
import hashlib
import json
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
SAMPLES = HERE.parent / "samples"
JPEG_PATH = SAMPLES / "synthetic-demo.jpg"
JS_PATH = SAMPLES / "sample-data.js"

WIDTH = 960
HEIGHT = 720

FICTIONAL = {
    "make": "AcmeCam",
    "camera": "AcmeCam X100 Pro",
    "owner": "Alice Example",
    "email": "alice@example.com",
    "serial": "SYNTHETIC-0001",
    "caption": "Synthetic fictional sample for the MetaClean Web Demo (not a real photograph)",
    "city": "Example City",
    "country": "Exampleland",
}


def build_visual() -> Image.Image:
    img = Image.new("RGB", (WIDTH, HEIGHT), color=(18, 28, 44))
    draw = ImageDraw.Draw(img)
    for y in range(0, HEIGHT, 36):
        shade = 28 + (y // 36) % 6 * 10
        draw.rectangle((0, y, WIDTH, y + 17), fill=(shade, shade + 12, shade + 28))
    for x in range(0, WIDTH, 48):
        draw.line((x, 0, x, HEIGHT), fill=(44, 60, 84), width=1)
    draw.rectangle((30, 30, WIDTH - 30, HEIGHT - 30), outline=(235, 238, 245), width=4)

    draw.rectangle((70, 200, WIDTH - 70, 470), fill=(238, 241, 247))
    title_font = ImageFont.load_default(size=52)
    sub_font = ImageFont.load_default(size=22)
    small_font = ImageFont.load_default(size=18)

    title = "SYNTHETIC SAMPLE"
    sub = "NOT A REAL PHOTOGRAPH — MetaClean Web Demo"
    footer = f"{FICTIONAL['camera']} | {FICTIONAL['owner']} | {FICTIONAL['serial']}"

    for text, font, y, fill in (
        (title, title_font, 240, (10, 20, 32)),
        (sub, sub_font, 320, (40, 52, 68)),
        (footer, small_font, 375, (70, 80, 96)),
    ):
        box = draw.textbbox((0, 0), text, font=font)
        w = box[2] - box[0]
        draw.text(((WIDTH - w) // 2, y), text, font=font, fill=fill)

    draw.text((60, 560), "Fictional metadata: GPS near 0,0 · Alice Example · alice@example.com", font=small_font, fill=(210, 218, 228))
    draw.text((60, 590), "Generated for testing the MetaClean Web Demo. No personal data.", font=small_font, fill=(160, 170, 184))

    for cx, cy in ((30, 30), (WIDTH - 30, 30), (30, HEIGHT - 30), (WIDTH - 30, HEIGHT - 30)):
        draw.ellipse((cx - 12, cy - 12, cx + 12, cy + 12), outline=(235, 238, 245), width=3)
    return img


def write_metadata(path: Path) -> None:
    args = [
        "-overwrite_original",
        f"-Make={FICTIONAL['make']}",
        f"-Model={FICTIONAL['camera']}",
        f"-Artist={FICTIONAL['owner']}",
        f"-Copyright=Copyright 2026 {FICTIONAL['owner']}",
        f"-ImageDescription={FICTIONAL['caption']}",
        "-Software=MetaClean Web Demo Sample Generator",
        "-DateTimeOriginal=2026:01:02 03:04:05",
        "-CreateDate=2026:01:02 03:04:05",
        "-ModifyDate=2026:01:02 03:04:05",
        f"-OwnerName={FICTIONAL['owner']}",
        f"-SerialNumber={FICTIONAL['serial']}",
        f"-BodySerialNumber={FICTIONAL['serial']}",
        "-LensMake=AcmeCam",
        "-LensModel=AcmeLens 24-70mm F2.8 SYNTH",
        "-ExposureTime=1/250",
        "-FNumber=2.8",
        "-ISO=200",
        "-FocalLength=35",
        "-GPSLatitude=0.0005",
        "-GPSLatitudeRef=N",
        "-GPSLongitude=0.0005",
        "-GPSLongitudeRef=E",
        "-GPSAltitude=12.5",
        "-GPSAltitudeRef=Above",
        "-GPSDateStamp=2026:01:02",
        "-GPSTimeStamp=03:04:05",
        f"-IPTC:By-line={FICTIONAL['owner']}",
        f"-IPTC:CopyrightNotice=Copyright 2026 {FICTIONAL['owner']}",
        f"-IPTC:Caption-Abstract={FICTIONAL['caption']}",
        "-IPTC:Keywords=synthetic",
        "-IPTC:Keywords+=web-demo",
        "-IPTC:Keywords+=fictional",
        f"-IPTC:City={FICTIONAL['city']}",
        f"-IPTC:Country-PrimaryLocationName={FICTIONAL['country']}",
        f"-XMP-dc:Creator={FICTIONAL['owner']}",
        f"-XMP-dc:Description={FICTIONAL['caption']}",
        "-XMP-dc:Subject=synthetic",
        "-XMP-dc:Subject+=web-demo",
        f"-XMP-dc:Identifier={FICTIONAL['serial']}",
        "-XMP-xmp:CreatorTool=MetaClean Web Demo Sample Generator",
        f"-XMP:CreatorContactInfo={{CiEmailWork={FICTIONAL['email']},CiAdrCity={FICTIONAL['city']}}}",
        str(path),
    ]
    result = subprocess.run(["exiftool", *args], capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise RuntimeError(f"exiftool failed: {result.stderr.strip() or result.stdout.strip()}")


def main() -> int:
    SAMPLES.mkdir(parents=True, exist_ok=True)
    build_visual().save(JPEG_PATH, "JPEG", quality=84, optimize=True)
    write_metadata(JPEG_PATH)
    raw = JPEG_PATH.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()

    payload = base64.b64encode(raw).decode("ascii")
    JS_PATH.write_text(
        "/* Generated by web-demo/tools/make_sample.py — fictional synthetic sample. */\n"
        "window.METACLEAN_SAMPLE = Object.freeze({\n"
        f"  filename: \"synthetic-demo.jpg\",\n"
        "  mimeType: \"image/jpeg\",\n"
        f"  width: {WIDTH},\n"
        f"  height: {HEIGHT},\n"
        f"  sha256: \"{digest}\",\n"
        "  description: \"Synthetic sample with fictional EXIF/GPS data (Alice Example, near 0,0).\",\n"
        f"  base64: \"{payload}\"\n"
        "});\n",
        encoding="utf-8",
    )

    meta = subprocess.run(
        ["exiftool", "-j", "-G1", "-s", str(JPEG_PATH)],
        capture_output=True,
        text=True,
        check=True,
    )
    record = json.loads(meta.stdout)[0]
    for expected in (
        FICTIONAL["owner"],
        FICTIONAL["email"],
        FICTIONAL["serial"],
        "GPS:GPSLatitude",
        "GPS:GPSLongitude",
    ):
        if expected not in json.dumps(record):
            raise RuntimeError(f"missing expected metadata: {expected}")

    print(json.dumps({
        "path": str(JPEG_PATH.relative_to(SAMPLES.parent)),
        "bytes": len(raw),
        "sha256": digest,
        "base64_js_bytes": JS_PATH.stat().st_size,
    }, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
