"""TEMPORARY diagnostics: track a widget's width across resize."""

from __future__ import annotations

import os
import pathlib

from .helpers import process_events, wait_until_idle


def _scan(window, qapp, image):
    window.navigate("scanner")
    page = window.pages["scanner"]
    page.load_paths([str(image)], auto_scan=True)
    wait_until_idle(window.controller)
    process_events(qapp, rounds=10)
    return page


def test_track_risk_card_width(window, qapp, jpeg_with_gps_and_date) -> None:
    page = _scan(window, qapp, jpeg_with_gps_and_date)
    report = [f"=== DIAG platform={os.name} ==="]
    for width in (1360, 1100, 1080, 1360):
        window.resize(width, 720)
        for _ in range(12):
            process_events(qapp)
        report.append(
            f"resize({width}): win={window.width()} page={page.width()} "
            f"canvas={page._canvas.width()} viewport={page.scroll.viewport().width()} "
            f"canvasMinHint={page._canvas.minimumSizeHint().width()} "
            f"stack_w={page.stack.width()} stackMinHint={page.stack.minimumSizeHint().width()} "
            f"riskCard={page.risk_card.width()} riskMinHint={page.risk_card.minimumSizeHint().width()} "
            f"riskParent={page.risk_card.parentWidget().metaObject().className() if page.risk_card.parentWidget() else None}"
        )
    text = "\n".join(report)
    print(text)
    pathlib.Path("layout_diagnostics.txt").write_text(text, encoding="utf-8")
    assert page is not None
