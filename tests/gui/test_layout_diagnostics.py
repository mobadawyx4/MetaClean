"""TEMPORARY diagnostic: explain the constant 32px scroll overflow."""

from __future__ import annotations

import pathlib

from .helpers import process_events, wait_until_idle


def _scan(window, qapp, image):
    window.navigate("scanner")
    page = window.pages["scanner"]
    page.load_paths([str(image)], auto_scan=True)
    wait_until_idle(window.controller)
    process_events(qapp, rounds=10)
    return page


def test_explain_32(window, qapp, jpeg_with_gps_and_date) -> None:
    page = _scan(window, qapp, jpeg_with_gps_and_date)
    report = []
    for width in (1366, 1080):
        window.resize(width, 720)
        for _ in range(15):
            process_events(qapp)
        bar = page.scroll
        vbar = bar.verticalScrollBar()
        hbar = bar.horizontalScrollBar()
        report.append(
            f"win={window.width()} viewport={bar.viewport().width()} "
            f"canvasW={page._canvas.width()} canvasMinW={page._canvas.minimumWidth()} "
            f"canvasMinHint={page._canvas.minimumSizeHint().width()} "
            f"hMax={hbar.maximum()} vVisible={vbar.isVisible()} vW={vbar.width()} "
            f"vpolicy={bar.verticalScrollBarPolicy().name} "
            f"wResizable={bar.widgetResizable()} frame={bar.frameWidth()} "
            f"vpMargins={bar.viewportMargins().left()}/{bar.viewportMargins().right()}"
        )
    text = "\n".join(report)
    print(text)
    pathlib.Path("layout_diagnostics.txt").write_text(text, encoding="utf-8")
    assert page is not None
