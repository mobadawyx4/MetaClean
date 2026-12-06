"""TEMPORARY diagnostics for the Windows responsive-layout issue.

This module is committed only to the temporary validation branch so the
GitHub Actions Windows runner can print the real widget hierarchy.  It is
removed before the change is proposed for main.
"""

from __future__ import annotations

import os

from PySide6.QtWidgets import QApplication, QScrollArea, QWidget

from .helpers import process_events, wait_until_idle


def _dump(widget: QWidget, indent: int = 0) -> None:
    pad = "  " * indent
    policy = widget.sizePolicy()
    try:
        minhint = widget.minimumSizeHint().width()
    except Exception:
        minhint = -1
    try:
        sizhint = widget.sizeHint().width()
    except Exception:
        minhint = -1
    parent = widget.parentWidget()
    print(
        f"{pad}{widget.metaObject().className()} "
        f"name={widget.objectName()!r} "
        f"w={widget.width()} min={widget.minimumWidth()} max={widget.maximumWidth()} "
        f"minHint={minhint} sizeHint={sizhint} "
        f"policy={policy.horizontalPolicy().name} "
        f"parent={parent.metaObject().className() if parent else None}"
    )


def _walk(widget: QWidget, depth: int = 0, maxdepth: int = 4) -> None:
    _dump(widget, depth)
    if depth >= maxdepth:
        return
    for child in widget.findChildren(QWidget, options=None):
        if child.parentWidget() is widget:
            _walk(child, depth + 1, maxdepth)


def _scan(window, qapp, image):
    window.navigate("scanner")
    page = window.pages["scanner"]
    page.load_paths([str(image)], auto_scan=True)
    wait_until_idle(window.controller)
    process_events(qapp, rounds=10)
    return page


def test_dump_layout_diagnostics(window, qapp, jpeg_with_gps_and_date) -> None:
    print("=== DIAGNOSTIC: platform", os.name)
    page = _scan(window, qapp, jpeg_with_gps_and_date)
    for width in (1360, 1200, 1080):
        window.resize(width, 720)
        for _ in range(12):
            process_events(qapp)
        print(f"\n=== window.resize({width}) -> win={window.width()} page={page.width()} ===")
        print("--- page scroll area ---")
        _dump(page.scroll)
        _dump(page._canvas)
        print("--- direct canvas children ---")
        for child in page._canvas.findChildren(QWidget, options=None):
            if child.parentWidget() is page._canvas:
                _dump(child)
        print("--- risk card subtree ---")
        _walk(page.risk_card, 0, 3)
        print("--- metadata panel ---")
        _walk(page.metadata_panel, 0, 2)
    # Force a pass so CI shows output even if asserts are added later.
    assert page is not None
