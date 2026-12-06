"""Capture genuine MetaClean 2.0.4 application screenshots.

Run with ``QT_QPA_PLATFORM=offscreen``.  The script drives the real MainWindow,
performs real scans and plan generation through the configured backend, and
saves the rendered window.  No mockups or synthetic UI are produced.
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
WORK = Path("/tmp/opencode/metaclean-2.0.4-screenshots")


def process(app: QApplication, rounds: int = 5) -> None:
    for _ in range(rounds):
        app.processEvents()


def wait_idle(controller, timeout_ms: int = 180_000) -> None:
    if not controller.busy:
        return
    loop = QEventLoop()
    timer = QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(loop.quit)
    controller.busy_changed.connect(lambda busy: loop.quit() if not busy else None)
    timer.start(timeout_ms)
    loop.exec()
    timer.stop()


def wait_until(predicate, timeout_ms: int = 60_000) -> None:
    loop = QEventLoop()
    timer = QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(loop.quit)
    timer.start(timeout_ms)

    def poll() -> None:
        if predicate():
            timer.stop()
            loop.quit()
        else:
            QTimer.singleShot(50, poll)

    QTimer.singleShot(50, poll)
    loop.exec()


def build_sample_image(path: Path) -> None:
    image = Image.new("RGB", (1600, 1067), (38, 58, 84))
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
    WORK.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    image_path = WORK / "launch-planning.jpg"
    build_sample_image(image_path)

    app = QApplication.instance() or QApplication([])
    qsettings = QSettings(str(WORK / "settings.ini"), QSettings.Format.IniFormat)
    qsettings.setValue("appearance/theme", "dark")
    qsettings.setValue("scan/default_mode", "standard")
    qsettings.sync()
    settings = Settings(qsettings)

    window = MainWindow(settings)
    window.resize(1600, 1000)
    window.show()
    process(app)

    def grab(name: str) -> None:
        process(app)
        path = OUT / name
        if not window.grab().save(str(path)):
            raise RuntimeError(f"failed to save {path}")
        print(f"saved {path.relative_to(ROOT)}")

    def scroll_to(page, widget) -> None:
        page.scroll.verticalScrollBar().setValue(0)
        process(app)
        bar = page.scroll.verticalScrollBar()
        target = widget.mapTo(page._canvas, widget.rect().topLeft()).y()
        bar.setValue(min(bar.maximum(), max(0, target - 12)))
        process(app)

    # Dashboard: real session counters and clean empty state.
    window.navigate("dashboard")
    process(app)
    grab("gui-2.0.4-dashboard.png")

    # Scanner: a real scan of the sample image.
    window.navigate("scanner")
    page = window.pages["scanner"]
    page.load_paths([str(image_path)], auto_scan=True)
    wait_idle(window.controller)
    process(app)
    scroll_to(page, page.risk_card)
    grab("gui-2.0.4-scanner.png")

    # Privacy Cleaner: automatic analysis plus the deterministic plan preview.
    window.navigate("cleaner")
    page = window.pages["cleaner"]
    page.load_file(str(image_path))
    wait_until(lambda: page._source_scan_runner is None and page._plan is not None)
    process(app)
    scroll_to(page, page.preview)
    grab("gui-2.0.4-cleaner.png")

    # Batch Processing: configuration and empty state.
    window.navigate("batch")
    window.clean_group_button.clearFocus()
    window.operation_bar.set_idle()
    process(app)
    grab("gui-2.0.4-batch.png")

    # Reports: a real redacted JSON preview.
    window.navigate("reports")
    page = window.pages["reports"]
    page.confirmer = lambda *args, **kwargs: True
    page.load_file(str(image_path))
    page.format_combo.setCurrentIndex(page.format_combo.findData("json"))
    page.output_selector.set_path(str(WORK / "preview.json"))
    page.start_preview()
    wait_idle(window.controller)
    process(app)
    scroll_to(page, page.summary_card)
    grab("gui-2.0.4-reports.png")

    # Settings: appearance, defaults and runtime information.
    window.navigate("settings")
    window.clean_group_button.clearFocus()
    window.operation_bar.set_idle()
    process(app)
    grab("gui-2.0.4-settings.png")

    window.close()
    process(app)


if __name__ == "__main__":
    main()
