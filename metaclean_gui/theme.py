"""Visual design tokens and Qt stylesheet for the MetaClean desktop UI."""

from __future__ import annotations

from dataclasses import dataclass, asdict
from string import Template
from typing import Dict

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication


@dataclass(frozen=True)
class Theme:
    """One complete colour theme."""

    key: str
    name: str
    is_dark: bool
    bg: str
    bg_alt: str
    sidebar: str
    sidebar_alt: str
    surface: str
    surface_alt: str
    surface_hover: str
    border: str
    border_strong: str
    text: str
    muted: str
    faint: str
    primary: str
    primary_text: str
    primary_hover: str
    primary_press: str
    primary_soft: str
    secondary: str
    secondary_soft: str
    success: str
    success_soft: str
    warning: str
    warning_soft: str
    danger: str
    danger_soft: str
    critical: str
    critical_soft: str
    info: str
    info_soft: str


DARK = Theme(
    key="dark",
    name="Dark",
    is_dark=True,
    bg="#0A0C0F",
    bg_alt="#0C0F13",
    sidebar="#0A0C0F",
    sidebar_alt="#0C0F12",
    surface="#101317",
    surface_alt="#15181D",
    surface_hover="#1A1E24",
    border="#22262D",
    border_strong="#30353D",
    text="#F1F2F4",
    muted="#9BA0A8",
    faint="#80858E",
    primary="#F1C15B",
    primary_text="#F1C15B",
    primary_hover="#FFD27A",
    primary_press="#D9A845",
    primary_soft="#2A2416",
    secondary="#8FE3A8",
    secondary_soft="#17271E",
    success="#84D6A4",
    success_soft="#14261B",
    warning="#EC9555",
    warning_soft="#321E11",
    danger="#E2777D",
    danger_soft="#2A171A",
    critical="#E58AA8",
    critical_soft="#2A171D",
    info="#A8B0BD",
    info_soft="#1C2026",
)

LIGHT = Theme(
    key="light",
    name="Light",
    is_dark=False,
    bg="#F3F2EE",
    bg_alt="#ECEAE4",
    sidebar="#FAF9F6",
    sidebar_alt="#F5F3EE",
    surface="#FFFFFF",
    surface_alt="#F8F7F3",
    surface_hover="#F0EEE8",
    border="#E2DED4",
    border_strong="#CFC9BC",
    text="#17181B",
    muted="#646871",
    faint="#5F636B",
    primary="#A87312",
    primary_text="#7A4F00",
    primary_hover="#C58A1A",
    primary_press="#8A5A00",
    primary_soft="#FBEFD6",
    secondary="#2C7A54",
    secondary_soft="#E6F3EC",
    success="#1F7A4D",
    success_soft="#E6F3EC",
    warning="#8A430F",
    warning_soft="#F7E9DE",
    danger="#B43A3F",
    danger_soft="#FBE8E9",
    critical="#A83A5A",
    critical_soft="#FBE8ED",
    info="#4B5563",
    info_soft="#EEF0F3",
)

THEMES: Dict[str, Theme] = {"dark": DARK, "light": LIGHT}
DEFAULT_THEME = "dark"

_current: Theme = DARK


def get_theme(name: str | None) -> Theme:
    return THEMES.get((name or "").strip().lower(), DARK)


def current_theme() -> Theme:
    return _current


def theme_choices() -> list[tuple[str, str]]:
    return [(theme.key, theme.name) for theme in THEMES.values()]


_QSS = Template(
    """
* { outline: 0; }
QWidget {
    color: $text;
    font-size: 10.5pt;
}
QMainWindow, QWidget#appRoot, QWidget#pageRoot {
    background: $bg;
}
QFrame#sidebar {
    background: $sidebar;
    border-right: 1px solid $border;
}
QFrame#pageHeader {
    background: $bg;
}
QLabel#brandName {
    font-size: 11pt;
    font-weight: 700;
    color: $text;
}
QLabel#brandTagline {
    font-size: 9pt;
    color: $faint;
}
QLabel#eyebrow {
    color: $muted;
    font-size: 9pt;
    font-weight: 700;
    letter-spacing: 1.4px;
}
QLabel#pageTitle {
    font-size: 24pt;
    font-weight: 700;
    color: $text;
}
QLabel#pageSubtitle {
    font-size: 10pt;
    color: $muted;
}
QLabel#sectionTitle {
    font-size: 11pt;
    font-weight: 600;
    color: $text;
}
QLabel#muted {
    color: $muted;
}
QLabel#faint {
    color: $faint;
}
QLabel#mono {
    font-family: "JetBrains Mono", "Fira Code", "DejaVu Sans Mono", monospace;
    font-size: 9pt;
    color: $muted;
}
QLabel#statValue {
    font-size: 25pt;
    font-weight: 700;
    color: $text;
}
QLabel#statLabel {
    font-size: 9pt;
    font-weight: 600;
    color: $muted;
}
QLabel#statHint {
    font-size: 9pt;
    color: $faint;
}
QLabel#bigScore {
    font-size: 34pt;
    font-weight: 700;
    color: $text;
}
QLabel#scoreSuffix {
    color: $faint;
    font-size: 9pt;
}
QLabel#emptyTitle {
    font-size: 13pt;
    font-weight: 600;
    color: $text;
}
QLabel#emptyText {
    color: $muted;
    font-size: 9.5pt;
}
QLabel#badge {
    border-radius: 9px;
    padding: 2px 9px;
    font-size: 9pt;
    font-weight: 700;
}
QLabel#badge[level="CRITICAL"] { background: $critical_soft; color: $critical; border: 1px solid $critical; }
QLabel#badge[level="HIGH"]     { background: $danger_soft;   color: $danger;   border: 1px solid $danger; }
QLabel#badge[level="MEDIUM"]   { background: $warning_soft;  color: $warning;  border: 1px solid $warning; }
QLabel#badge[level="LOW"]      { background: $success_soft;  color: $success;  border: 1px solid $success; }
QLabel#badge[level="INFORMATIONAL"] { background: $info_soft; color: $info;    border: 1px solid $info; }
QLabel#badge[level="CLEAN"]    { background: $success_soft;  color: $success;  border: 1px solid $success; }
QLabel#badge[level="WARNING"]  { background: $warning_soft;  color: $warning;  border: 1px solid $warning; }
QLabel#badge[level="DANGER"]   { background: $danger_soft;   color: $danger;   border: 1px solid $danger; }
QLabel#badge[level="NEUTRAL"]  { background: $surface_hover; color: $muted;    border: 1px solid $border_strong; }
QLabel#badge[level="PRIMARY"]  { background: $primary_soft;  color: $primary_text;  border: 1px solid $primary; }
QLabel#statusPill {
    background: $surface_alt;
    border: 1px solid $border;
    border-radius: 10px;
    padding: 5px 11px;
    color: $muted;
    font-size: 9pt;
}
QLabel#statusPill[level="ok"]  { background: $success_soft; color: $success; border-color: $success; }
QLabel#statusPill[level="warn"]{ background: $warning_soft; color: $warning; border-color: $warning; }
QLabel#statusPill[level="bad"] { background: $danger_soft;  color: $danger;  border-color: $danger; }

QFrame[card="true"] {
    background: $surface;
    border: 1px solid $border;
    border-radius: 16px;
}
QFrame[card="true"][tone="alt"] {
    background: $surface_alt;
}
QFrame[card="true"][tone="soft"] {
    background: $surface_alt;
    border-color: $border;
}
QFrame[card="true"][accent="true"] {
    border: 1px solid $border_strong;
}
QFrame#imageDropZone {
    background: $surface_alt;
    border: 1px dashed $border_strong;
    border-radius: 12px;
}
QFrame#imageDropZone[filled="true"] {
    border-style: solid;
    border-color: $border_strong;
}
QFrame#imageDropZone[dropActive="true"] {
    background: $primary_soft;
    border: 2px dashed $primary;
}
QLabel#dropTitle {
    color: $text;
    font-size: 10pt;
    font-weight: 600;
}
QLabel#dropHint {
    color: $muted;
    font-size: 9pt;
}
QLabel#dropCount {
    color: $faint;
    font-size: 9pt;
    font-weight: 600;
}
QFrame[categoryItem="true"] {
    background: transparent;
    border: 1px solid transparent;
    border-left: 3px solid transparent;
    border-radius: 11px;
}
QFrame[categoryItem="true"]:hover {
    background: $surface_hover;
}
QFrame[categoryItem="true"][active="true"] {
    background: $surface_hover;
    border-color: $border;
    border-left: 3px solid $primary;
}
QLabel#categoryTitle {
    color: $text;
    font-size: 9.5pt;
    font-weight: 600;
}
QLabel#categoryDesc {
    color: $faint;
    font-size: 9pt;
}
QLabel#categoryCount {
    color: $muted;
    font-size: 9pt;
    font-weight: 600;
}
QFrame#flowStrip {
    background: $surface;
    border: 1px solid $border;
    border-radius: 14px;
}
QFrame#flowDivider {
    background: $border;
    border: 0;
    max-width: 1px;
    min-width: 1px;
}
QLabel#stepIndex {
    color: $faint;
    font-size: 9pt;
    font-weight: 600;
}
QLabel#stepLabel {
    color: $faint;
    font-size: 10pt;
}
QWidget#flowStep[stepState="current"] QLabel#stepIndex {
    color: $primary_text;
    font-weight: 700;
}
QWidget#flowStep[stepState="current"] QLabel#stepLabel {
    color: $text;
    font-weight: 600;
}
QWidget#flowStep[stepState="done"] QLabel#stepIndex {
    color: $success;
}
QWidget#flowStep[stepState="done"] QLabel#stepLabel {
    color: $muted;
}
QFrame#sidebarSeparator, QFrame#separator {
    background: $border;
    border: 0;
    max-height: 1px;
    min-height: 1px;
}
QFrame#banner {
    border-radius: 11px;
    border: 1px solid $border;
    background: $surface_alt;
}
QFrame#banner[level="info"]    { background: $info_soft;    border-color: $info; }
QFrame#banner[level="success"] { background: $success_soft; border-color: $success; }
QFrame#banner[level="warning"] { background: $warning_soft; border-color: $warning; }
QFrame#banner[level="error"]   { background: $danger_soft;  border-color: $danger; }
QLabel#bannerTitle { font-weight: 700; }
QLabel#bannerText  { color: $muted; }

QPushButton {
    background: $surface_alt;
    border: 1px solid $border;
    border-radius: 10px;
    padding: 9px 16px;
    color: $text;
    font-weight: 500;
}
QPushButton:hover {
    background: $surface_hover;
    border-color: $border_strong;
}
QPushButton:pressed {
    background: $surface;
}
QPushButton:disabled {
    color: $faint;
    background: $surface_alt;
    border-color: $border;
}
QPushButton[variant="primary"] {
    background: $primary;
    border: 1px solid $primary;
    color: #17130A;
    font-weight: 600;
    padding: 9px 17px;
}
QPushButton[variant="primary"]:hover {
    background: $primary_hover;
    border-color: $primary_hover;
}
QPushButton[variant="primary"]:pressed {
    background: $primary_press;
    border-color: $primary_press;
}
QPushButton[variant="primary"]:disabled {
    background: $surface_alt;
    border-color: $border;
    color: $faint;
}
QPushButton[variant="secondary"] {
    background: $surface_alt;
    border: 1px solid $border;
    color: $text;
    font-weight: 600;
}
QPushButton[variant="secondary"]:hover {
    background: $surface_hover;
    border-color: $border_strong;
}
QPushButton[variant="danger"] {
    background: $danger_soft;
    border: 1px solid $danger;
    color: $danger;
    font-weight: 600;
}
QPushButton[variant="ghost"] {
    background: transparent;
    border: 1px solid transparent;
    color: $muted;
}
QPushButton[variant="ghost"]:hover {
    background: $surface_hover;
    color: $text;
    border-color: $border;
}
/* Keyboard focus is visible for every interactive control.  The global
   outline reset above is replaced with an accessible, theme-aware ring. */
QPushButton:focus {
    border: 2px solid $primary;
    background: $surface_hover;
}
QPushButton[variant="primary"]:focus {
    border: 2px solid $text;
}
QPushButton[variant="danger"]:focus {
    border: 2px solid $danger;
    background: $danger_soft;
}
QPushButton#navButton:focus, QPushButton#subNavButton:focus,
QPushButton#navGroupButton:focus {
    border: 1px solid $primary;
    background: $primary_soft;
    color: $text;
}
QCheckBox:focus, QRadioButton:focus {
    background: $primary_soft;
    border-radius: 6px;
}
QTableView:focus, QTableWidget:focus, QListWidget:focus {
    border: 2px solid $primary;
}
QPushButton#headerAction {
    border-radius: 20px;
    padding: 10px 22px;
    min-height: 42px;
    font-size: 10pt;
}
QPushButton#navButton {
    text-align: left;
    padding: 10px 12px;
    border-radius: 10px;
    border: 1px solid transparent;
    background: transparent;
    color: $muted;
    font-weight: 500;
}
QPushButton#navButton:hover {
    background: $surface_hover;
    color: $text;
}
QPushButton#navButton:checked {
    background: $surface_hover;
    color: $text;
    font-weight: 600;
}
QPushButton#subNavButton {
    text-align: left;
    padding: 9px 12px 9px 35px;
    border-radius: 9px;
    border: 1px solid transparent;
    background: transparent;
    color: $muted;
    font-weight: 500;
}
QPushButton#subNavButton:hover {
    background: $surface_hover;
    color: $text;
}
QPushButton#subNavButton:checked {
    background: $surface_hover;
    color: $text;
    font-weight: 600;
}
QPushButton#navGroupButton {
    text-align: left;
    padding: 10px 12px;
    border-radius: 10px;
    border: 1px solid transparent;
    border-left: 3px solid transparent;
    background: transparent;
    color: $muted;
    font-weight: 500;
}
QPushButton#navGroupButton:hover {
    background: $surface_hover;
    color: $text;
}
QPushButton#navGroupButton[groupActive="true"] {
    background: $surface;
    border-color: $border;
    border-left: 3px solid $primary;
    color: $text;
    font-weight: 600;
}
QPushButton#iconButton {
    background: transparent;
    border: 1px solid $border;
    border-radius: 10px;
    padding: 5px;
}
QPushButton#iconButton:hover {
    background: $surface_hover;
    border-color: $border_strong;
}
QPushButton#linkButton {
    background: transparent;
    border: 0;
    padding: 4px 2px;
    color: $primary_text;
    font-weight: 600;
}
QPushButton#linkButton:hover {
    color: $primary_hover;
}

QLineEdit, QPlainTextEdit, QTextBrowser, QTextEdit, QSpinBox, QComboBox {
    background: $bg_alt;
    border: 1px solid $border;
    border-radius: 10px;
    padding: 8px 12px;
    selection-background-color: $primary;
    selection-color: #17130A;
}
QLineEdit:focus, QPlainTextEdit:focus, QTextBrowser:focus,
QTextEdit:focus, QSpinBox:focus, QComboBox:focus {
    border-color: $primary;
}
QLineEdit:disabled, QPlainTextEdit:disabled, QSpinBox:disabled, QComboBox:disabled {
    color: $faint;
    background: $surface_alt;
}
QLineEdit[readOnly="true"] {
    color: $muted;
}
QComboBox::drop-down {
    border: 0;
    width: 24px;
}
QComboBox QAbstractItemView {
    background: $surface;
    border: 1px solid $border_strong;
    border-radius: 8px;
    selection-background-color: $primary_soft;
    selection-color: $text;
    padding: 4px;
    outline: 0;
}
QSpinBox::up-button, QSpinBox::down-button {
    width: 18px;
    border: 0;
    background: transparent;
}

QCheckBox, QRadioButton {
    spacing: 8px;
    color: $text;
}
QCheckBox:disabled, QRadioButton:disabled {
    color: $faint;
}

QListWidget, QTableView, QTableWidget {
    background: $surface;
    alternate-background-color: $surface_alt;
    border: 1px solid $border;
    border-radius: 11px;
    padding: 4px;
    gridline-color: $border;
    selection-background-color: $primary_soft;
    selection-color: $text;
}
QListWidget::item {
    padding: 7px 9px;
    border-radius: 7px;
}
QListWidget::item:hover {
    background: $surface_hover;
}
QListWidget::item:selected {
    background: $primary_soft;
    color: $text;
}
QTableView::item, QTableWidget::item {
    padding: 5px 7px;
    border-bottom: 1px solid $border;
}
QTableView::item:selected, QTableWidget::item:selected {
    background: $primary_soft;
    color: $text;
}
QHeaderView::section {
    background: $surface_alt;
    color: $muted;
    border: 0;
    border-bottom: 1px solid $border;
    padding: 7px 8px;
    font-size: 9pt;
    font-weight: 700;
}
QTableCornerButton::section {
    background: $surface_alt;
    border: 0;
}

QScrollArea {
    background: transparent;
    border: 0;
}
QScrollArea > QWidget > QWidget {
    background: transparent;
}
QScrollBar:vertical {
    background: transparent;
    width: 10px;
    margin: 2px;
}
QScrollBar::handle:vertical {
    background: $border_strong;
    min-height: 28px;
    border-radius: 5px;
}
QScrollBar::handle:vertical:hover { background: $faint; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar:horizontal {
    background: transparent;
    height: 10px;
    margin: 2px;
}
QScrollBar::handle:horizontal {
    background: $border_strong;
    min-width: 28px;
    border-radius: 5px;
}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }

QProgressBar {
    background: $surface_alt;
    border: 0;
    border-radius: 4px;
    height: 7px;
    text-align: center;
    color: transparent;
}
QProgressBar::chunk {
    background: $primary;
    border-radius: 4px;
}
QProgressBar[risk="CRITICAL"]::chunk { background: $critical; }
QProgressBar[risk="HIGH"]::chunk     { background: $danger; }
QProgressBar[risk="MEDIUM"]::chunk   { background: $warning; }
QProgressBar[risk="LOW"]::chunk      { background: $success; }
QProgressBar[risk="INFORMATIONAL"]::chunk { background: $info; }

QSplitter::handle {
    background: transparent;
    width: 8px;
}
QSplitter::handle:hover {
    background: $border;
}

QToolTip {
    background: $surface;
    color: $text;
    border: 1px solid $border_strong;
    padding: 5px 8px;
    border-radius: 6px;
}
QMenu {
    background: $surface;
    border: 1px solid $border_strong;
    padding: 5px;
}
QMenu::item {
    padding: 6px 18px;
    border-radius: 6px;
}
QMenu::item:selected {
    background: $primary_soft;
}
QStatusBar {
    background: $bg_alt;
    border-top: 1px solid $border;
    color: $muted;
}
QStatusBar::item { border: 0; }
QFrame#operationBar {
    background: $bg_alt;
    border-top: 1px solid $border;
}
QFrame#iconTile {
    background: $surface_alt;
    border: 1px solid $border;
    border-radius: 10px;
}
QFrame#topBar {
    background: $bg;
    border-bottom: 1px solid $border;
}
QFrame#contentShell {
    background: $bg;
}
QLabel#summaryValue {
    font-size: 26pt;
    font-weight: 700;
    color: $text;
}
QLabel#summaryLabel {
    color: $muted;
    font-size: 9pt;
}
QLabel#accentValue {
    font-size: 16pt;
    font-weight: 700;
    color: $primary_text;
}
QLabel#successValue {
    font-size: 16pt;
    font-weight: 700;
    color: $success;
}
QLabel#summaryHint {
    color: $faint;
    font-size: 9pt;
}
QLabel#riskScore {
    font-size: 30pt;
    font-weight: 700;
    color: $text;
}
QLabel#riskConcernTitle {
    color: $faint;
    font-size: 9pt;
    font-weight: 700;
    letter-spacing: 0.8px;
}
QLabel#riskConcern {
    color: $muted;
    font-size: 9.5pt;
}
QLabel#riskComponent {
    color: $faint;
    font-family: "JetBrains Mono", "Fira Code", "DejaVu Sans Mono", monospace;
    font-size: 9pt;
}
QLabel#severityCounter {
    background: $surface_alt;
    color: $muted;
    border: 1px solid $border;
    border-radius: 9px;
    padding: 3px 10px;
    font-size: 9pt;
    font-weight: 700;
}
QLabel#severityCounter[level="CRITICAL"] { background: $critical_soft; color: $critical; border-color: $critical; }
QLabel#severityCounter[level="HIGH"]     { background: $danger_soft;   color: $danger;   border-color: $danger; }
QLabel#severityCounter[level="MEDIUM"]   { background: $warning_soft;  color: $warning;  border-color: $warning; }
QLabel#severityCounter[level="LOW"]      { background: $success_soft;  color: $success;  border-color: $success; }
QFrame[findingRow="true"] {
    background: transparent;
    border: 0;
    border-bottom: 1px solid $border;
}
QFrame[findingRow="true"]:hover {
    background: $surface_hover;
}
QFrame[findingRow="true"][selected="true"] {
    background: $surface_hover;
    border-left: 2px solid $primary;
}
QLabel#findingField {
    font-size: 9.5pt;
    font-weight: 600;
    color: $text;
}
QLabel#findingCategory {
    color: $faint;
    font-size: 9pt;
}
QLabel#findingValue {
    color: $muted;
    font-family: "JetBrains Mono", "Fira Code", "DejaVu Sans Mono", monospace;
    font-size: 9pt;
}
QLabel#findingDetailKey {
    color: $faint;
    font-size: 9pt;
    font-weight: 600;
}
QLabel#findingDetailValue {
    color: $muted;
    font-size: 9pt;
}
QScrollArea#findingsScroll {
    background: transparent;
    border: 0;
}
"""
)


def build_stylesheet(theme: Theme) -> str:
    return _QSS.substitute(**asdict(theme))


def apply_theme(app: QApplication, name: str | None) -> Theme:
    """Apply a theme to the running application and return it."""
    global _current
    theme = get_theme(name)
    _current = theme

    app.setStyle("Fusion")
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor(theme.bg))
    palette.setColor(QPalette.ColorRole.WindowText, QColor(theme.text))
    palette.setColor(QPalette.ColorRole.Base, QColor(theme.bg_alt))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor(theme.surface_alt))
    palette.setColor(QPalette.ColorRole.Text, QColor(theme.text))
    palette.setColor(QPalette.ColorRole.Button, QColor(theme.surface_alt))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor(theme.text))
    palette.setColor(QPalette.ColorRole.Highlight, QColor(theme.primary))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#FFFFFF"))
    palette.setColor(QPalette.ColorRole.ToolTipBase, QColor(theme.surface))
    palette.setColor(QPalette.ColorRole.ToolTipText, QColor(theme.text))
    palette.setColor(QPalette.ColorRole.PlaceholderText, QColor(theme.faint))
    palette.setColor(QPalette.ColorRole.Link, QColor(theme.secondary))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, QColor(theme.faint))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, QColor(theme.faint))
    app.setPalette(palette)
    app.setStyleSheet(build_stylesheet(theme))
    return theme
