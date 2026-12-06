"""TEMPORARY diagnostics: canvas min width vs viewport at 1080."""

from __future__ import annotations

import os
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


def test_canvas_minwidth(window, qapp, jpeg_with_gps_and_date) -> None:
    page = _scan(window, qapp, jpeg_with_gps_and_date)
    window.resize(1080, 720)
    for _ in range(15):
        process_events(qapp)
    vp = page.scroll.viewport().width()
    canvas = page._canvas
    report = [
        f"=== DIAG nt win={window.width()} page={page.width()} viewport={vp} "
        f"canvasMinHint={canvas.minimumSizeHint().width()} canvasW={canvas.width()} "
        f"contentMargins={page.content.contentsMargins().left()}/{page.content.contentsMargins().right()} "
        f"hscrollMax={page.scroll.horizontalScrollBar().maximum()} ==="
    ]
    # Min hint contributions of each direct canvas child.
    for child in [c for c in canvas.children() if isinstance(c, QWidget)]:
        report.append(
            f"child {child.metaObject().className()} name={child.objectName()!r} "
            f"minHint={child.minimumSizeHint().width()} w={child.width()}"
        )
    # Widest remaining labels regardless of wrap.
    rows = []
    for lbl in canvas.findChildren(QLabel):
        h = lbl.minimumSizeHint().width()
        if h >= 300:
            rows.append((h, lbl.objectName(), lbl.wordWrap(), (lbl.text() or "")[:45].replace("\n", " ")))
    rows.sort(reverse=True)
    for h, name, wrap, text in rows[:10]:
        report.append(f"  label minHint={h} wrap={wrap} name={name!r} {text!r}")
    text = "\n".join(report)
    print(text)
    pathlib.Path("layout_diagnostics.txt").write_text(text, encoding="utf-8")
    assert page is not None
