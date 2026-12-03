"""Capture the Reports summary card for the Scanner-scope QA record.

The Reports page must keep its original risk card.  Run with
``QT_QPA_PLATFORM=xcb`` against the real window to produce the screenshots.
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


def process(app: QApplication, rounds: int = 5) -> None:
    for _ in range(rounds):
        app.processEvents()


def wait_idle(controller, timeout_ms: int = 120_000) -> None:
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


def build_sample_image(path: Path) -> None:
    image = Image.new("RGB", (640, 427), (38, 58, 84))
    exif = image.getexif()
    exif[0x010F] = "AcmeCam"
    exif[0x0110] = "X100 Pro"
    exif[0x013B] = "Alice Example"
    exif[0x010E] = "Product launch planning notes for the internal roadmap."
    exif[0x8769] = {0x9003: "2026:06:15 14:30:00"}
    exif[0x8825] = {
        0x0001: "N",
        0x0002: (Fraction(37, 1), Fraction(46, 1), Fraction(2976, 100)),
        0x0003: "W",
        0x0004: (Fraction(122, 1), Fraction(25, 1), Fraction(984, 100)),
    }
    image.save(path, "JPEG", exif=exif, quality=90)


def main() -> None:
    work = Path("/tmp/opencode/metaclean-reports-capture")
    work.mkdir(parents=True, exist_ok=True)
    image_path = work / "report-sample.jpg"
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
    window.navigate("reports")
    page = window.pages["reports"]
    page.confirmer = lambda *args, **kwargs: True
    page.load_file(str(image_path))
    index = page.format_combo.findData("json")
    page.format_combo.setCurrentIndex(index)
    page.output_selector.set_path(str(work / "preview.json"))
    page.start_preview()
    wait_idle(window.controller)
    process(app)

    def show_summary() -> None:
        process(app)
        bar = page.scroll.verticalScrollBar()
        target = page.summary_card.mapTo(
            page._canvas, page.summary_card.rect().topLeft()
        ).y()
        bar.setValue(min(bar.maximum(), max(0, target - 12)))
        process(app)

    def grab(name: str) -> None:
        process(app)
        path = OUT / name
        if not window.grab().save(str(path)):
            raise RuntimeError(f"failed to save {path}")
        print(f"saved {path.relative_to(ROOT)}")

    window.apply_theme("dark", persist=False)
    show_summary()
    grab("reports-original-design-final.png")

    window.apply_theme("light", persist=False)
    show_summary()
    grab("reports-original-design-light-final.png")

    window.close()
    process(app)


if __name__ == "__main__":
    main()
