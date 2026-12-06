"""TEMPORARY diagnostics: residual 32px overflow at window 1080."""

from __future__ import annotations

import pathlib

from PySide6.QtWidgets import QLabel, QWidget

from .helpers import process_events, wait_until_idle


def _scan(window, qapp, image):
    window.navigate("scanner")
    page = window.pages["scanner"]
    page.load_paths([str(image)], auto_scan=True)
    wait_until_idle(window.controller)
    process_events(qapp, rounds=10)
    return page


def test_residual_overflow(window, qapp, jpeg_with_gps_and_date) -> None:
    page = _scan(window, qapp, jpeg_with_gps_and_date)
    report = []
    for width in (1366, 1100, 1080):
        window.resize(width, 720)
        for _ in range(15):
            process_events(qapp)
        vp = page.scroll.viewport().width()
        canvas = page._canvas
        report.append(
            f"\nwin={window.width()} page={page.width()} viewport={vp} "
            f"canvasW={canvas.width()} canvasMinHint={canvas.minimumSizeHint().width()} "
            f"hscrollMax={page.scroll.horizontalScrollBar().maximum()} "
            f"margins={page.content.contentsMargins().left()}+{page.content.contentsMargins().right()}"
        )
        for child in [c for c in canvas.children() if isinstance(c, QWidget)]:
            report.append(
                f"  child {child.metaObject().className()} name={child.objectName()!r} "
                f"minHint={child.minimumSizeHint().width()} w={child.width()}"
            )
        # widest labels regardless
        rows = []
        for lbl in canvas.findChildren(QLabel):
            h = lbl.minimumSizeHint().width()
            if h >= 200:
                rows.append((h, lbl.objectName(), (lbl.text() or "")[:40].replace("\n", " ")))
        rows.sort(reverse=True)
        for h, name, text in rows[:6]:
            report.append(f"    label minHint={h} name={name!r} {text!r}")
    text = "\n".join(report)
    print(text)
    pathlib.Path("layout_diagnostics.txt").write_text(text, encoding="utf-8")
    assert page is not None
