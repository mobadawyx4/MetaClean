"""TEMPORARY diagnostics: locate the 744px mono label's ancestry."""

from __future__ import annotations

import pathlib

from PySide6.QtWidgets import QLabel

from .helpers import process_events, wait_until_idle


def _scan(window, qapp, image):
    window.navigate("scanner")
    page = window.pages["scanner"]
    page.load_paths([str(image)], auto_scan=True)
    wait_until_idle(window.controller)
    process_events(qapp, rounds=10)
    return page


def test_locate_mono_label(window, qapp, jpeg_with_gps_and_date) -> None:
    page = _scan(window, qapp, jpeg_with_gps_and_date)
    window.resize(1080, 720)
    for _ in range(12):
        process_events(qapp)
    report = []
    for lbl in page.findChildren(QLabel):
        if lbl.objectName() == "mono" and lbl.minimumSizeHint().width() >= 400:
            chain = []
            p = lbl
            while p is not None:
                chain.append(
                    f"{p.metaObject().className()}:{p.objectName()}[{getattr(p,'title','')}]"
                )
                p = p.parentWidget()
            report.append(
                f"mono minHint={lbl.minimumSizeHint().width()} text={(lbl.text() or '')[:50]!r}\n"
                f"  policy={lbl.sizePolicy().horizontalPolicy().name} wrap={lbl.wordWrap()}\n"
                f"  chain={' > '.join(chain)}"
            )
    text = "\n".join(report) or "no wide mono labels"
    print(text)
    pathlib.Path("layout_diagnostics.txt").write_text(text, encoding="utf-8")
    assert page is not None
