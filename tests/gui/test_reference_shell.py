"""Reference-style shell: sidebar groups, header actions and step strip."""

from __future__ import annotations

from PySide6.QtWidgets import QPushButton

from .helpers import process_events


def _header_texts(window) -> list[str]:
    texts = []
    for index in range(window.header_actions.count()):
        widget = window.header_actions.itemAt(index).widget()
        if isinstance(widget, QPushButton):
            texts.append(widget.text())
    return texts


def test_sidebar_groups_and_cleanup_subnavigation(window, qapp) -> None:
    assert set(window._nav_buttons) == {
        "dashboard",
        "scanner",
        "cleaner",
        "verification",
        "sharecheck",
        "batch",
        "reports",
        "settings",
        "about",
    }
    assert window.clean_subnav.isVisible() is True

    window.navigate("scanner")
    process_events(qapp)
    assert window._nav_buttons["scanner"].isChecked() is True
    assert window.clean_group_button.property("groupActive") is True
    assert "Metadata Scanner" in window.title_label.text()

    window.clean_group_button.click()
    process_events(qapp)
    assert window.clean_subnav.isVisible() is False
    window.clean_group_button.click()
    process_events(qapp)
    assert window.clean_subnav.isVisible() is True

    window.navigate("batch")
    process_events(qapp)
    assert window._nav_buttons["batch"].isChecked() is True
    assert window.clean_group_button.property("groupActive") is False


def test_header_actions_are_page_specific(window, qapp) -> None:
    expected = {
        "dashboard": ["Scan image", "Clean image"],
        "scanner": [],
        "cleaner": [],
        "verification": ["Open image", "Verify"],
        "sharecheck": ["Open image", "Check image"],
        "batch": ["Choose folder", "Start batch"],
        "reports": ["Generate preview", "Export report"],
        "settings": [],
        "about": [],
    }
    for key, texts in expected.items():
        window.navigate(key)
        process_events(qapp)
        assert _header_texts(window) == texts


def test_header_action_invokes_the_current_page_method(
    window, qapp, monkeypatch
) -> None:
    called = {"verify": False}

    def fake_verify() -> None:
        called["verify"] = True

    verification = window.pages["verification"]
    monkeypatch.setattr(verification, "start_verify", fake_verify)
    window.navigate("verification")
    process_events(qapp)

    buttons = [
        window.header_actions.itemAt(index).widget()
        for index in range(window.header_actions.count())
    ]
    verify_button = next(b for b in buttons if b.text() == "Verify")
    verify_button.click()
    assert called["verify"] is True


def test_flow_strip_has_three_contextual_steps(window, qapp) -> None:
    window.navigate("dashboard")
    process_events(qapp)
    assert [label.text() for label in window.flow._labels] == [
        "Scan an image",
        "Clean or verify",
        "Review results",
    ]
    assert "Inspect the session" not in [
        label.text() for label in window.flow._labels
    ]
    assert window.flow.step_states()[0] == "current"

    window.navigate("scanner")
    process_events(qapp)
    assert [label.text() for label in window.flow._labels] == [
        "Load an image",
        "Scan metadata",
        "Review findings",
    ]
    assert window.eyebrow_label.text() == "EVERYDAY CARE"

    window.navigate("batch")
    process_events(qapp)
    assert [label.text() for label in window.flow._labels] == [
        "Choose folders",
        "Configure options",
        "Process the batch",
    ]
    assert window.eyebrow_label.text() == "PROTECTION"

    window.navigate("sharecheck")
    process_events(qapp)
    assert [label.text() for label in window.flow._labels] == [
        "Pick image & target",
        "Check what is exposed",
        "Prepare safe copy",
    ]
    assert window.eyebrow_label.text() == "SHARE CHECK"


def test_dashboard_scan_is_the_primary_action(window, qapp) -> None:
    window.navigate("dashboard")
    process_events(qapp)
    buttons = [
        window.header_actions.itemAt(index).widget()
        for index in range(window.header_actions.count())
    ]
    assert [button.text() for button in buttons] == ["Scan image", "Clean image"]
    assert buttons[0].property("variant") == "primary"
    assert buttons[1].property("variant") == "secondary"


def test_every_page_navigates_in_both_themes(window, qapp) -> None:
    for theme in ("dark", "light"):
        window.apply_theme(theme, persist=False)
        for key in window.pages:
            window.navigate(key)
            process_events(qapp)
            assert window.stack.currentWidget() is window.pages[key]
            assert window._nav_buttons[key].isChecked() is True
            assert [label.text() for label in window.flow._labels].count("") == 0


def test_dashboard_summary_updates_with_session(window, qapp, jpeg_with_gps_and_date) -> None:
    page = window.pages["scanner"]
    window.navigate("scanner")
    page.load_paths([str(jpeg_with_gps_and_date)], auto_scan=True)
    from .helpers import wait_until_idle

    wait_until_idle(window.controller)
    process_events(qapp)
    window.navigate("dashboard")
    process_events(qapp)
    dashboard = window.pages["dashboard"]
    assert dashboard.summary_scanned.text() == "1"
    assert dashboard.summary_sensitive.text() == str(window.session.sensitive_findings)
