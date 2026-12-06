"""TEMPORARY diagnostics: find the exact widget pinning the page width."""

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


def test_find_width_driver(window, qapp, jpeg_with_gps_and_date) -> None:
    page = _scan(window, qapp, jpeg_with_gps_and_date)
    window.resize(1080, 720)
    for _ in range(12):
        process_events(qapp)

    report = [f"=== DIAG platform={os.name} win={window.width()} page={page.width()} ==="]

    # Rank every label by minimumSizeHint width (the token that pins layout).
    rows = []
    for lbl in page.findChildren(QLabel):
        try:
            hint = lbl.minimumSizeHint().width()
        except Exception:
            continue
        if hint >= 400:
            text = (lbl.text() or "")[:60].replace("\n", " ")
            rows.append((hint, lbl.metaObject().className(), lbl.objectName(), lbl.wordWrap(), text))
    rows.sort(reverse=True)
    report.append("--- top labels by minimumSizeHint ---")
    for hint, cls, name, wrap, text in rows[:20]:
        report.append(f"  minHint={hint} wrap={wrap} name={name!r} text={text!r}")

    # Rank non-label widgets by minimumWidth
    report.append("--- widgets with minimumWidth > 100 ---")
    for w in page.findChildren(QWidget):
        if w.minimumWidth() > 100:
            report.append(f"  min={w.minimumWidth()} {w.metaObject().className()} name={w.objectName()!r}")

    report.append(f"page._canvas minHint={page._canvas.minimumSizeHint().width()}")
    report.append(f"page.scroll.viewport w={page.scroll.viewport().width()}")

    text = "\n".join(report)
    print(text)
    pathlib.Path("layout_diagnostics.txt").write_text(text, encoding="utf-8")
    assert page is not None
