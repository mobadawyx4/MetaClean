"""Capture real MetaClean scanner screenshots for the redesign QA record.

Run with QT_QPA_PLATFORM=offscreen.  The script drives the real MainWindow,
performs a real scan through the configured backend, and grabs the window.
"""

from __future__ import annotations

import os
import sys
from fractions import Fraction
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PIL import Image  # noqa: E402
from PySide6.QtCore import QEventLoop, QSettings, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from metaclean_gui.main_window import MainWindow  # noqa: E402
from metaclean_gui.settings import Settings  # noqa: E402

OUT = ROOT / "docs" / "images"
OUT.mkdir(parents=True, exist_ok=True)


def process(app: QApplication, rounds: int = 4) -> None:
    for _ in range(rounds):
        app.processEvents()


def wait_idle(controller, timeout_ms: int = 180_000) -> None:
    if not controller.busy:
        return
    loop = QEventLoop()
    timer = QTimer()
    timer.setSingleShot(True)
    timed_out = {"value": False}

    def on_timeout() -> None:
        timed_out["value"] = True
        loop.quit()

    def on_busy(busy: bool) -> None:
        if not busy:
            timer.stop()
            loop.quit()

    timer.timeout.connect(on_timeout)
    controller.busy_changed.connect(on_busy)
    timer.start(timeout_ms)
    loop.exec()
    controller.busy_changed.disconnect(on_busy)
    timer.stop()
    if timed_out["value"]:
        raise RuntimeError("scan did not finish before the timeout")


def build_sample_image(path: Path) -> None:
    image = Image.new("RGB", (1600, 1067), (38, 58, 84))
    # Add a subtle gradient so the preview is recognisable.
    pixels = image.load()
    for y in range(image.height):
        for x in range(0, image.width, 4):
            shade = 30 + int(50 * (x / image.width)) + int(25 * (y / image.height))
            pixels[x, y] = (shade, shade + 22, shade + 45)
    exif = image.getexif()
    exif[0x010F] = "AcmeCam"
    exif[0x0110] = "X100 Pro"
    exif[0x013B] = "Alice Example"
    exif[0x010E] = (
        "Product launch planning notes for the internal roadmap. "
        "Contact alice@example.com for the review copy."
    )
    exif[0x0131] = "MetaClean QA"
    exif[0x8769] = {
        0x9003: "2026:06:15 14:30:00",
        0x9004: "2026:06:15 14:30:00",
    }
    exif[0x8825] = {
        0x0001: "N",
        0x0002: (Fraction(37, 1), Fraction(46, 1), Fraction(2976, 100)),
        0x0003: "W",
        0x0004: (Fraction(122, 1), Fraction(25, 1), Fraction(984, 100)),
        0x0006: Fraction(15, 1),
    }
    image.save(path, "JPEG", exif=exif, quality=92)


def main() -> None:
    work = Path("/tmp/opencode/metaclean-screenshot")
    work.mkdir(parents=True, exist_ok=True)
    image_path = work / "launch-planning.jpg"
    build_sample_image(image_path)

    app = QApplication.instance() or QApplication([])
    qsettings = QSettings(str(work / "settings.ini"), QSettings.Format.IniFormat)
    qsettings.setValue("appearance/theme", "dark")
    qsettings.sync()
    settings = Settings(qsettings)

    window = MainWindow(settings)
    window.resize(1600, 1000)
    window.show()
    process(app)
    window.navigate("scanner")
    page = window.pages["scanner"]
    page.load_paths([str(image_path)], auto_scan=True)
    wait_idle(window.controller)
    process(app)
    page.scroll.verticalScrollBar().setValue(0)
    process(app)

    def grab(name: str) -> None:
        process(app)
        path = OUT / name
        ok = window.grab().save(str(path))
        if not ok:
            raise RuntimeError(f"failed to save {path}")
        print(f"saved {path.relative_to(ROOT)}")

    # Dark and light compact views: risk summary and sensitive summary together.
    def show_results_top() -> None:
        process(app)
        bar = page.scroll.verticalScrollBar()
        target = page.risk_card.mapTo(page._canvas, page.risk_card.rect().topLeft()).y()
        bar.setValue(min(bar.maximum(), max(0, target - 12)))
        process(app)

    window.apply_theme("dark", persist=False)
    show_results_top()
    grab("scanner-redesign-dark-compact.png")

    window.apply_theme("light", persist=False)
    show_results_top()
    grab("scanner-redesign-light-compact.png")

    # GPS collapsed and expanded.
    window.apply_theme("dark", persist=False)
    gps = page.metadata_panel.gps_card
    gps._set_details_open(False)
    page.scroll.ensureWidgetVisible(gps, 0, 24)
    process(app)
    grab("scanner-redesign-gps-collapsed.png")
    gps._set_details_open(True)
    page.scroll.ensureWidgetVisible(gps, 0, 24)
    process(app)
    grab("scanner-redesign-gps-expanded.png")

    # Expanded finding details.
    sensitive = page.metadata_panel.sensitive_card
    if sensitive.finding_rows:
        sensitive.finding_rows[0].set_expanded(True)
    page.scroll.ensureWidgetVisible(sensitive, 0, 24)
    process(app)
    grab("scanner-redesign-finding-expanded.png")

    # Metadata browser.
    page.metadata_panel.set_technical_visible(True)
    process(app)
    bar = page.scroll.verticalScrollBar()
    target = page.metadata_panel.technical_section.mapTo(
        page._canvas, page.metadata_panel.technical_section.rect().topLeft()
    ).y()
    bar.setValue(min(bar.maximum(), max(0, target - 12)))
    process(app)
    grab("scanner-redesign-metadata-browser.png")

    # File overview and preview at the end of the results flow.
    target = page.file_card.mapTo(
        page._canvas, page.file_card.rect().topLeft()
    ).y()
    bar.setValue(min(bar.maximum(), max(0, target - 12)))
    process(app)
    grab("scanner-redesign-file-preview.png")

    window.close()
    process(app)


if __name__ == "__main__":
    main()
