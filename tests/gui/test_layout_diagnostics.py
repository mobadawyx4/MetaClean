"""TEMPORARY diagnostics for the Windows responsive-layout issue.

Committed only to the temporary validation branch so the GitHub Actions
Windows runner can print the real widget hierarchy.  Removed before the change
is proposed for main.
"""

from __future__ import annotations

import os

from PySide6.QtWidgets import QWidget

from .helpers import process_events, wait_until_idle


def _line(widget: QWidget, indent: int) -> str:
    policy = widget.sizePolicy()
    try:
        minhint = widget.minimumSizeHint().width()
    except Exception:
        minhint = -1
    try:
        sizhint = widget.sizeHint().width()
    except Exception:
        sizhint = -1
    parent = widget.parentWidget()
    return (
        f"{'  ' * indent}{widget.metaObject().className()} "
        f"name={widget.objectName()!r} w={widget.width()} "
        f"min={widget.minimumWidth()} max={widget.maximumWidth()} "
        f"minHint={minhint} sizeHint={sizhint} "
        f"pol={policy.horizontalPolicy().name} "
        f"parent={parent.metaObject().className() if parent else None}"
    )


def _children(widget: QWidget):
    return [c for c in widget.children() if isinstance(c, QWidget)]


def _dump_tree(widget: QWidget, indent: int = 0, maxdepth: int = 3) -> None:
    print(_line(widget, indent))
    if indent >= maxdepth:
        return
    for child in _children(widget):
        _dump_tree(child, indent + 1, maxdepth)


def _find_wide(min_width: int = 1000) -> list[str]:
    """Report every widget whose minimumSizeHint (or min width) is large."""
    app = __import__("PySide6.QtWidgets", fromlist=["QApplication"]).QApplication.instance()
    out = []
    for top in app.topLevelWidgets():
        for child in [top] + top.findChildren(QWidget):
            try:
                hint = child.minimumSizeHint().width()
            except Exception:
                hint = -1
            if child.minimumWidth() >= min_width or hint >= min_width:
                chain = []
                p = child
                while p is not None:
                    chain.append(f"{p.metaObject().className()}:{p.objectName()}")
                    p = p.parentWidget()
                out.append(
                    f"minWidth={child.minimumWidth()} minHint={hint} "
                    f"w={child.width()} chain={' < '.join(chain)}"
                )
    return out


def _scan(window, qapp, image):
    window.navigate("scanner")
    page = window.pages["scanner"]
    page.load_paths([str(image)], auto_scan=True)
    wait_until_idle(window.controller)
    process_events(qapp, rounds=10)
    return page


def test_dump_layout_diagnostics(window, qapp, jpeg_with_gps_and_date) -> None:
    import pathlib

    report: list[str] = []
    report.append(f"=== DIAGNOSTIC: platform {os.name} ===")
    page = _scan(window, qapp, jpeg_with_gps_and_date)
    for width in (1360, 1080):
        window.resize(width, 720)
        for _ in range(12):
            process_events(qapp)
        report.append(
            f"\n=== window.resize({width}) -> win={window.width()} "
            f"page={page.width()} viewport={page.scroll.viewport().width()} ==="
        )
        report.append("--- scroll viewport + canvas ---")
        report.append(_line(page.scroll.viewport(), 1))
        report.append(_line(page._canvas, 1))
        report.append("--- canvas direct children ---")
        for child in _children(page._canvas):
            report.append(_line(child, 2))
        report.append("--- widgets with min width/hint >= 1000 ---")
        for row in _find_wide(1000):
            report.append("  " + row)
    text = "\n".join(report)
    print(text)
    pathlib.Path("layout_diagnostics.txt").write_text(text, encoding="utf-8")
    assert page is not None
