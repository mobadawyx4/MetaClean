"""TEMPORARY diagnostic: non-label widgets forcing canvas width."""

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


def test_nonlabel_widths(window, qapp, jpeg_with_gps_and_date) -> None:
    page = _scan(window, qapp, jpeg_with_gps_and_date)
    window.resize(1366, 720)
    for _ in range(15):
        process_events(qapp)
    rows = []
    for w in page.findChildren(QWidget):
        try:
            hint = w.minimumSizeHint().width()
        except Exception:
            hint = -1
        # skip the QLabels already handled
        if isinstance(w, QLabel):
            continue
        if hint >= 120:
            chain = []
            p = w
            while p is not None and len(chain) < 6:
                chain.append(f"{p.metaObject().className()}:{p.objectName()}")
                p = p.parentWidget()
            rows.append((hint, " > ".join(chain), w.width()))
    rows.sort(reverse=True)
    report = [f"=== DIAG canvasMinHint={page._canvas.minimumSizeHint().width()} ==="]
    for hint, chain, w in rows[:25]:
        report.append(f"  minHint={hint} w={w} chain={chain}")
    text = "\n".join(report)
    print(text)
    pathlib.Path("layout_diagnostics.txt").write_text(text, encoding="utf-8")
    assert page is not None
