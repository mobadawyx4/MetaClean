"""Release metadata and changelog truth tests."""

from __future__ import annotations

from pathlib import Path

import config
from metaclean_gui import __version__ as gui_version
from metaclean_gui.geocoding import USER_AGENT

ROOT = Path(__file__).resolve().parents[1]


def test_versions_are_consistent_for_release() -> None:
    assert config.APP_VERSION == "2.0.5"
    assert gui_version == config.APP_VERSION
    assert USER_AGENT.startswith(f"MetaClean/{config.APP_VERSION} ")


def test_changelog_records_only_evidenced_release_dates() -> None:
    text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "## [2.0.5] — 2026-12-20" in text
    assert "## [2.0.4] — 2026-12-06" in text
    assert "## [2.0.3] — 2026-12-05" in text
    assert "## [2.0.2] — date not recorded in repository history" in text
    assert "## [2.0.1] — date not recorded in repository history" in text
    assert "## [2.0.0] — 2026-11-18" in text
    assert "2026-12-19" not in text


def test_readme_version_matches_application_version() -> None:
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    assert f"**Version {config.APP_VERSION}**" in text
