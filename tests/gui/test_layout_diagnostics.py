"""TEMPORARY diagnostics: per-stack-page and per-label min widths."""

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


def test_stack_pages(window, qapp, jpeg_with_gps_and_date) -> None:
    page = _scan(window, qapp, jpeg_with_gps_and_date)
    window.resize(1080, 720)
    for _ in range(12):
        process_events(qapp)
    report = [f"=== DIAG platform={os.name} stackMinHint={page.stack.minimumSizeHint().width()} ==="]
    for i in range(page.stack.count()):
        w = page.stack.widget(i)
        report.append(
            f"page[{i}] {w.metaObject().className()} minHint={w.minimumSizeHint().width()} "
            f"w={w.width()}"
        )
        rows = []
        for lbl in w.findChildren(QLabel):
            h = lbl.minimumSizeHint().width()
            if h >= 300:
                rows.append((h, lbl.objectName(), lbl.wordWrap(), (lbl.text() or "")[:50].replace("\n", " ")))
        rows.sort(reverse=True)
        for h, name, wrap, text in rows[:8]:
            report.append(f"    label minHint={h} wrap={wrap} name={name!r} {text!r}")
        for child in w.findChildren(QWidget):
            if child.minimumWidth() >= 300:
                report.append(
                    f"    widget min={child.minimumWidth()} {child.metaObject().className()} name={child.objectName()!r}"
                )
    text = "\n".join(report)
    print(text)
    pathlib.Path("layout_diagnostics.txt").write_text(text, encoding="utf-8")
    assert page is not None
