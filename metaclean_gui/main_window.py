"""Main application window, sidebar navigation and global status."""

from __future__ import annotations

from typing import Dict, Optional

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

import config
from metaclean_gui import icons, theme
from metaclean_gui.pages.about import AboutPage
from metaclean_gui.pages.batch import BatchPage
from metaclean_gui.pages.cleaner import CleanerPage
from metaclean_gui.pages.dashboard import DashboardPage
from metaclean_gui.pages.reports import ReportsPage
from metaclean_gui.pages.scanner import ScannerPage
from metaclean_gui.pages.settings import SettingsPage
from metaclean_gui.pages.share_check import ShareCheckPage
from metaclean_gui.pages.verification import VerificationPage
from metaclean_gui.session import SessionStore
from metaclean_gui.settings import Settings
from metaclean_gui.util import (
    label,
    refresh_themed_icons,
    repolish,
    set_themed_icon,
    themed_button,
    themed_icon_label,
)
from metaclean_gui.widgets.cards import Card
from metaclean_gui.widgets.flow import FlowSteps
from metaclean_gui.widgets.operation import OperationBar, Toast
from metaclean_gui.workers import OperationController, TaskRunner


NAV_ITEMS = (
    ("dashboard", "Dashboard", "dashboard", "MAIN"),
    ("scanner", "Metadata Scanner", "scan", "CLEAN"),
    ("cleaner", "Privacy Cleaner", "clean", "CLEAN"),
    ("verification", "Verification", "verify", "CLEAN"),
    ("sharecheck", "Share Check", "share", "PROTECTION"),
    ("batch", "Batch Processing", "shield", "PROTECTION"),
    ("reports", "Reports", "reports", "PERFORMANCE"),
    ("settings", "Settings", "settings", "MANAGE"),
    ("about", "About MetaClean", "about", "MANAGE"),
)

CLEAN_PAGES = ("scanner", "cleaner", "verification")

PAGE_EYEBROWS = {
    "dashboard": "SESSION OVERVIEW",
    "scanner": "EVERYDAY CARE",
    "cleaner": "EVERYDAY CARE",
    "verification": "TRUST & VERIFICATION",
    "sharecheck": "SHARE CHECK",
    "batch": "PROTECTION",
    "reports": "AUDIT & REPORTING",
    "settings": "PREFERENCES",
    "about": "ABOUT METACLEAN",
}

FLOW_STEPS = {
    "dashboard": ("Scan an image", "Clean or verify", "Review results"),
    "scanner": ("Load an image", "Scan metadata", "Review findings"),
    "cleaner": ("Select an image", "Choose a profile", "Clean & verify"),
    "verification": ("Select an image", "Verify independently", "Review outcome"),
    "sharecheck": ("Pick image & target", "Check what is exposed", "Prepare safe copy"),
    "batch": ("Choose folders", "Configure options", "Process the batch"),
    "reports": ("Select a source", "Generate a preview", "Export securely"),
    "settings": ("Appearance", "Defaults", "Privacy & runtime"),
    "about": ("Version & scope", "Security model", "Limitations"),
}

# Which step is highlighted as "current" when a page is first entered.
FLOW_CURRENT = {
    "dashboard": 0,
    "scanner": 0,
    "cleaner": 0,
    "verification": 1,
    "sharecheck": 0,
    "batch": 0,
    "reports": 0,
}


class MainWindow(QMainWindow):
    def __init__(
        self,
        settings: Optional[Settings] = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.settings = settings or Settings()
        self.session = SessionStore(self)
        self.controller = OperationController(self)
        self._nav_buttons: Dict[str, QPushButton] = {}
        self._nav_group = QButtonGroup(self)
        self._nav_group.setExclusive(True)
        self._current_key = ""

        self.setWindowTitle(f"{config.APP_NAME} — Metadata Privacy Suite")
        self.setWindowIcon(icons.app_icon())
        # The scanner page's content (sensitive-findings table, image input and
        # GPS card) has a platform-dependent intrinsic minimum; on Windows font
        # metrics it reaches ~1124 px of content plus the 264 px sidebar.  Keep
        # the minimum window wide enough that no page clips or scrolls
        # horizontally, instead of letting a too-narrow window force overflow.
        self.setMinimumSize(1400, 720)
        self.resize(1400, 860)

        root = QWidget()
        root.setObjectName("appRoot")
        self.setCentralWidget(root)
        layout = QHBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.sidebar = self._build_sidebar()
        layout.addWidget(self.sidebar, 0)

        self.content_shell = QFrame()
        self.content_shell.setObjectName("contentShell")
        content_layout = QVBoxLayout(self.content_shell)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)

        self.pages = self._build_pages()

        self.header = self._build_header()
        content_layout.addWidget(self.header, 0)

        flow_shell = QWidget()
        flow_layout = QHBoxLayout(flow_shell)
        flow_layout.setContentsMargins(40, 0, 40, 10)
        flow_layout.setSpacing(0)
        self.flow = FlowSteps()
        flow_layout.addWidget(self.flow)
        content_layout.addWidget(flow_shell, 0)

        self.stack = QStackedWidget()
        for key, _title, _icon, _group in NAV_ITEMS:
            self.stack.addWidget(self.pages[key])
        content_layout.addWidget(self.stack, 1)

        self.operation_bar = OperationBar()
        self.operation_bar.cancel_button.clicked.connect(self._on_cancel_clicked)
        self.cancel_runner = None
        content_layout.addWidget(self.operation_bar, 0)
        layout.addWidget(self.content_shell, 1)

        self.toast = Toast(self.content_shell)

        self._wire_controller()
        self._install_shortcuts()
        self.apply_theme(self.settings.theme(), persist=False)
        self.navigate("dashboard")

    # ------------------------------------------------------------------
    def _build_sidebar(self) -> QFrame:
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(264)
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(14, 20, 14, 18)
        layout.setSpacing(4)

        brand = QHBoxLayout()
        brand.setSpacing(10)
        logo = QLabel()
        logo.setPixmap(icons.logo_pixmap(32))
        logo.setFixedSize(34, 34)
        brand.addWidget(logo, 0)
        brand.addWidget(label("MetaClean", "brandName"), 1)
        layout.addLayout(brand)
        layout.addSpacing(26)

        def nav_button(key: str, title: str, icon_name: str, *, sub: bool = False) -> QPushButton:
            nav = QPushButton(title)
            nav.setObjectName("subNavButton" if sub else "navButton")
            nav.setCheckable(True)
            nav.setCursor(Qt.CursorShape.PointingHandCursor)
            nav.setIconSize(QSize(18, 18))
            nav.setMinimumHeight(42)
            nav.setAccessibleName(title)
            index = next(
                (i for i, (k, _t, _icon, _g) in enumerate(NAV_ITEMS, 1) if k == key),
                None,
            )
            nav.setToolTip(
                f"Open {title}" + (f" (Ctrl+{index})" if index else "")
            )
            nav.clicked.connect(lambda _checked=False, k=key: self.navigate(k))
            self._nav_buttons[key] = nav
            self._nav_group.addButton(nav)
            return nav

        layout.addWidget(nav_button("dashboard", "Home", "dashboard"))

        self.clean_group_button = QPushButton("Clean up")
        self.clean_group_button.setObjectName("navGroupButton")
        self.clean_group_button.setCheckable(False)
        self.clean_group_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clean_group_button.setIconSize(QSize(18, 18))
        self.clean_group_button.setMinimumHeight(42)
        self.clean_group_button.setProperty("groupActive", False)
        self.clean_group_button.setAccessibleName("Show or hide the cleaning pages")
        self.clean_group_button.setToolTip("Show or hide the cleaning pages")
        self.clean_group_button.clicked.connect(self._toggle_clean_group)
        layout.addWidget(self.clean_group_button)

        self.clean_subnav = QWidget()
        sub_layout = QVBoxLayout(self.clean_subnav)
        sub_layout.setContentsMargins(0, 0, 0, 0)
        sub_layout.setSpacing(2)
        sub_layout.addWidget(nav_button("scanner", "Metadata Scanner", "scan", sub=True))
        sub_layout.addWidget(nav_button("cleaner", "Privacy Cleaner", "clean", sub=True))
        sub_layout.addWidget(nav_button("verification", "Verification", "verify", sub=True))
        layout.addWidget(self.clean_subnav)

        layout.addSpacing(6)
        tools = label("WORKFLOWS", "eyebrow")
        tools.setContentsMargins(8, 10, 0, 4)
        self._section_labels = {"WORKFLOWS": tools}
        layout.addWidget(tools)
        layout.addWidget(nav_button("sharecheck", "Share Check", "share"))
        layout.addWidget(nav_button("batch", "Batch Processing", "batch"))
        layout.addWidget(nav_button("reports", "Reports", "reports"))

        layout.addStretch(1)

        manage = label("MANAGE", "eyebrow")
        manage.setContentsMargins(8, 10, 0, 4)
        self._section_labels["MANAGE"] = manage
        layout.addWidget(manage)
        layout.addWidget(nav_button("settings", "Settings", "settings"))
        layout.addWidget(nav_button("about", "About MetaClean", "about"))

        layout.addSpacing(12)
        privacy = Card(tone="alt")
        privacy.body.setContentsMargins(12, 10, 12, 10)
        privacy.body.setSpacing(4)
        privacy_row = QHBoxLayout()
        privacy_row.setSpacing(8)
        privacy_row.addWidget(themed_icon_label("shield", 18, "primary"), 0)
        privacy_row.addWidget(label("Privacy by design", "sectionTitle"), 1)
        privacy.body.addLayout(privacy_row)
        privacy.body.addWidget(
            label(
                "Local processing. No telemetry, no cloud upload.",
                "faint",
                wrap=True,
            )
        )
        layout.addWidget(privacy)

        backend = (
            f"ExifTool {config.EXIFTOOL_VERSION}" if config.EXIFTOOL_AVAILABLE
            else "Pillow fallback"
        )
        self.sidebar_backend = label(backend, "faint")
        version = label(f"v{config.APP_VERSION}", "faint")
        for widget in (self.sidebar_backend, version):
            widget.setContentsMargins(8, 0, 0, 0)
            layout.addWidget(widget)
        return sidebar

    def _build_header(self) -> QFrame:
        header = QFrame()
        header.setObjectName("pageHeader")
        layout = QHBoxLayout(header)
        layout.setContentsMargins(40, 32, 40, 16)
        layout.setSpacing(20)

        title_column = QVBoxLayout()
        title_column.setContentsMargins(0, 0, 0, 0)
        title_column.setSpacing(4)

        eyebrow_row = QHBoxLayout()
        eyebrow_row.setContentsMargins(0, 0, 0, 0)
        eyebrow_row.setSpacing(7)
        self.eyebrow_icon = themed_icon_label("scan", 15, "primary")
        self.eyebrow_icon.setFixedSize(17, 17)
        eyebrow_row.addWidget(self.eyebrow_icon, 0)
        self.eyebrow_label = label("EVERYDAY CARE", "eyebrow")
        eyebrow_row.addWidget(self.eyebrow_label, 0)
        eyebrow_row.addStretch(1)
        title_column.addLayout(eyebrow_row)

        self.title_label = label("Dashboard", "pageTitle")
        self.subtitle_label = label("", "pageSubtitle")
        title_column.addWidget(self.title_label)
        title_column.addWidget(self.subtitle_label)
        layout.addLayout(title_column, 1)

        self.header_actions = QHBoxLayout()
        self.header_actions.setContentsMargins(0, 0, 0, 0)
        self.header_actions.setSpacing(10)
        layout.addLayout(self.header_actions, 0)

        self.theme_button = QPushButton()
        self.theme_button.setObjectName("iconButton")
        self.theme_button.setFixedSize(38, 38)
        self.theme_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.theme_button.setAccessibleName("Toggle light or dark theme")
        self.theme_button.setShortcut(QKeySequence("Ctrl+Shift+T"))
        self.theme_button.clicked.connect(self._toggle_theme)
        layout.addWidget(self.theme_button, 0, Qt.AlignmentFlag.AlignVCenter)
        return header

    def _toggle_clean_group(self) -> None:
        visible = not self.clean_subnav.isVisible()
        self.clean_subnav.setVisible(visible)
        self.clean_group_button.setToolTip(
            "Hide the cleaning pages" if visible else "Show the cleaning pages"
        )
        self._refresh_nav_icons()

    # ------------------------------------------------------------------
    def _build_pages(self) -> Dict[str, QWidget]:
        pages: Dict[str, QWidget] = {
            "dashboard": DashboardPage(
                self.session,
                quick_scan=self._quick_scan,
                quick_clean=self._quick_clean,
                drop_handler=self._handle_dashboard_drop,
                drop_enabled=self._dashboard_drop_enabled,
            ),
            "scanner": ScannerPage(self.session, self.controller, self.settings),
            "cleaner": CleanerPage(self.session, self.controller, self.settings),
            "verification": VerificationPage(self.session, self.controller, self.settings),
            "sharecheck": ShareCheckPage(self.session, self.controller, self.settings),
            "batch": BatchPage(self.session, self.controller, self.settings),
            "reports": ReportsPage(self.session, self.controller, self.settings),
            "settings": SettingsPage(self.settings, self.controller),
            "about": AboutPage(),
        }
        pages["settings"].theme_changed.connect(self._on_settings_theme)
        pages["settings"].presets_changed.connect(pages["cleaner"].refresh_profiles)
        pages["settings"].presets_changed.connect(pages["batch"].refresh_profiles)
        return pages

    def _wire_controller(self) -> None:
        self.controller.busy_changed.connect(self._on_busy_changed)
        self.controller.status_changed.connect(self._on_status_changed)
        self.controller.progress_changed.connect(self._on_progress_changed)
        self.controller.message.connect(self._on_message)

    def _install_shortcuts(self) -> None:
        for index, (key, _title, _icon, _group) in enumerate(NAV_ITEMS, 1):
            shortcut = QShortcut(QKeySequence(f"Ctrl+{index}"), self)
            shortcut.activated.connect(lambda k=key: self.navigate(k))

        # Global workflow shortcuts (active page handles them when supported).
        QShortcut(QKeySequence("Ctrl+O"), self).activated.connect(self._shortcut_open_image)
        QShortcut(QKeySequence("Ctrl+V"), self).activated.connect(self._shortcut_paste_image)
        QShortcut(QKeySequence("Ctrl+R"), self).activated.connect(self._shortcut_scan)
        QShortcut(QKeySequence("Ctrl+Shift+S"), self).activated.connect(self._shortcut_save_report)

    def _current_page(self):
        return self.pages.get(self._current_key)

    def _shortcut_open_image(self) -> None:
        page = self._current_page()
        for name in ("choose_file", "open_image", "browse_image"):
            fn = getattr(page, name, None)
            if callable(fn):
                try:
                    fn()
                except TypeError:
                    fn(False)
                return
        self.navigate("scanner")
        self.pages["scanner"].choose_file(auto_scan=True)

    def _shortcut_paste_image(self) -> None:
        page = self._current_page()
        fn = getattr(page, "paste_image", None)
        if callable(fn):
            fn()
            return
        self.navigate("scanner")
        self.pages["scanner"].paste_image()

    def _shortcut_scan(self) -> None:
        page = self._current_page()
        for name in ("start_scan", "scan_current", "start_verify"):
            fn = getattr(page, name, None)
            if callable(fn) and self._current_key in ("scanner", "verification"):
                fn()
                return
        self.navigate("scanner")
        self.pages["scanner"].start_scan()

    def _shortcut_save_report(self) -> None:
        page = self._current_page()
        if self._current_key == "reports" and hasattr(page, "start_export"):
            page.start_export()
            return
        self.navigate("reports")

    # ------------------------------------------------------------------
    def navigate(self, key: str) -> None:
        if key not in self.pages:
            return
        self._current_key = key
        self.stack.setCurrentWidget(self.pages[key])
        button = self._nav_buttons.get(key)
        if button is not None and not button.isChecked():
            button.setChecked(True)
        title = _page_title(self.pages[key])
        subtitle = _page_subtitle(self.pages[key])
        icon_name = next((i for k, _t, i, _g in NAV_ITEMS if k == key), "scan")
        self.eyebrow_label.setText(PAGE_EYEBROWS.get(key, "METACLEAN"))
        set_themed_icon(self.eyebrow_icon, icon_name, "primary", 15)
        self.title_label.setText(title)
        self.subtitle_label.setText(subtitle)
        self.flow.set_steps(FLOW_STEPS.get(key, ("", "", "")), FLOW_CURRENT.get(key, 0))
        self.flow.setVisible(key not in ("settings", "about"))
        self._refresh_clean_group()
        self._update_header_actions(key)
        self._refresh_nav_icons()
        page = self.pages[key]
        if hasattr(page, "on_show"):
            page.on_show()

    def _update_header_actions(self, key: str) -> None:
        while self.header_actions.count():
            item = self.header_actions.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()

        page = self.pages.get(key)
        if page is None:
            return
        specs = []
        if key == "dashboard":
            specs = [
                ("Scan image", "scan", "primary", "onPrimary", self._quick_scan),
                ("Clean image", "clean", "secondary", "muted", self._quick_clean),
            ]
        elif key == "verification":
            specs = [
                ("Open image", "folder", "secondary", "muted", page.choose_file),
                ("Verify", "verify", "primary", "onPrimary", page.start_verify),
            ]
        elif key == "sharecheck":
            specs = [
                ("Open image", "folder", "secondary", "muted", page.choose_file),
                ("Check image", "scan", "primary", "onPrimary", page.start_check),
            ]
        elif key == "batch":
            specs = [
                ("Choose folder", "folder", "secondary", "muted", page.choose_input),
                ("Start batch", "batch", "primary", "onPrimary", page.start_batch),
            ]
        elif key == "reports":
            specs = [
                (
                    "Generate preview",
                    "reports",
                    "secondary",
                    "muted",
                    page.start_preview,
                ),
                ("Export report", "folder", "primary", "onPrimary", page.start_export),
            ]

        # Shortcut hints per page/action so the buttons are discoverable (L11).
        shortcut_hints = {
            "Scan image": "Ctrl+O to choose, Ctrl+V to paste, Ctrl+R to scan",
            "Clean image": "Opens the Privacy Cleaner",
            "Open image": "Ctrl+O to choose an image",
            "Verify": "Runs an independent verification",
            "Check image": "Scans locally and shows the Share Check verdict",
            "Choose folder": "Select the folder to scan",
            "Start batch": "Starts scanning or cleaning the folder",
            "Generate preview": "Builds a preview from the current options",
            "Export report": "Ctrl+Shift+S to save the report",
        }
        for text, icon_name, variant, role, callback in specs:
            control = themed_button(
                text,
                icon_name,
                role=role,
                size=17,
                variant=variant,
                tooltip=text,
            )
            control.setObjectName("headerAction")
            control.setCursor(Qt.CursorShape.PointingHandCursor)
            control.clicked.connect(callback)
            if shortcut_hints.get(text):
                control.setToolTip(shortcut_hints[text])
            self.header_actions.addWidget(control)

    def _refresh_clean_group(self) -> None:
        active = self._current_key in CLEAN_PAGES
        self.clean_group_button.setProperty("groupActive", active)
        repolish(self.clean_group_button)
        if active and not self.clean_subnav.isVisible():
            self.clean_subnav.setVisible(True)
            self.clean_group_button.setToolTip("Hide the cleaning pages")

    def _refresh_nav_icons(self) -> None:
        current = theme.current_theme()
        for key, button in self._nav_buttons.items():
            icon_name = next((i for k, _t, i, _g in NAV_ITEMS if k == key), "dashboard")
            if key == self._current_key:
                color = current.text if key in CLEAN_PAGES else current.primary_text
            else:
                color = current.muted
            button.setIcon(icons.nav_icon(icon_name, color))
        group_color = current.primary_text if self._current_key in CLEAN_PAGES else current.muted
        chevron = "chevron-down" if self.clean_subnav.isVisible() else "chevron-right"
        self.clean_group_button.setIcon(icons.nav_icon(chevron, group_color))

    def _dashboard_drop_enabled(self) -> bool:
        scanner = self.pages.get("scanner") if hasattr(self, "pages") else None
        return scanner is not None and not getattr(scanner, "_busy", False)

    def _handle_dashboard_drop(self, event) -> bool:
        if not self._dashboard_drop_enabled():
            return False
        scanner = self.pages["scanner"]
        self.navigate("scanner")
        return bool(scanner.selector.handle_drop(event))

    def _quick_scan(self) -> None:
        self.navigate("scanner")
        scanner = self.pages["scanner"]
        if hasattr(scanner, "choose_file"):
            scanner.choose_file(auto_scan=True)

    def _quick_clean(self) -> None:
        self.navigate("cleaner")
        cleaner = self.pages["cleaner"]
        if hasattr(cleaner, "choose_file"):
            cleaner.choose_file()

    # ------------------------------------------------------------------
    def apply_theme(self, name: str, *, persist: bool = True) -> None:
        app = QApplication.instance()
        if app is None:
            return
        theme.apply_theme(app, name)
        if persist:
            self.settings.set_theme(theme.current_theme().key)
        refresh_themed_icons(self)
        dashboard = self.pages.get("dashboard") if hasattr(self, "pages") else None
        if dashboard is not None and hasattr(dashboard, "refresh"):
            dashboard.refresh()
        self._refresh_clean_group()
        self._refresh_nav_icons()
        self._refresh_theme_button()
        settings_page = self.pages.get("settings") if hasattr(self, "pages") else None
        if settings_page is not None and hasattr(settings_page, "set_theme_value"):
            settings_page.set_theme_value(theme.current_theme().key)
        # Page-local derived content (e.g. the themed report preview) must also
        # follow the new palette.
        for page in (self.pages.values() if hasattr(self, "pages") else []):
            if hasattr(page, "refresh_theme"):
                page.refresh_theme()
        if hasattr(self, "operation_bar"):
            if self.controller.busy:
                self.operation_bar.set_busy("Working…")
            else:
                self.operation_bar.set_message(
                    self.controller.last_message or "Ready",
                    self.controller.last_level,
                )
        if hasattr(self, "toast"):
            self.toast.setVisible(False)

    def _toggle_theme(self) -> None:
        new_key = "light" if theme.current_theme().is_dark else "dark"
        self.apply_theme(new_key, persist=True)

    def _on_settings_theme(self, key: str) -> None:
        self.apply_theme(key, persist=False)

    def _refresh_theme_button(self) -> None:
        current = theme.current_theme()
        icon_name = "moon" if current.is_dark else "sun"
        self.theme_button.setIcon(icons.icon(icon_name, current.muted, 18))
        self.theme_button.setToolTip(
            "Switch to light theme (Ctrl+Shift+T)"
            if current.is_dark
            else "Switch to dark theme (Ctrl+Shift+T)"
        )
        self.theme_button.setAccessibleName(
            "Switch to light theme"
            if current.is_dark
            else "Switch to dark theme"
        )

    # ------------------------------------------------------------------
    def _on_busy_changed(self, busy: bool) -> None:
        # L1: entering busy resets to progress; becoming idle leaves the last
        # outcome on screen (set by `_on_status_changed`/`_on_message`) so a
        # failure never flashes a green "Ready".
        if busy:
            self.operation_bar.set_busy("Working…")
        if hasattr(self, "operation_bar"):
            runner = getattr(self, "cancel_runner", None)
            available = bool(
                busy
                and runner is not None
                and getattr(runner, "is_running", False)
                and not getattr(runner, "cancel_requested", False)
            )
            self.operation_bar.set_cancel_available(available)

    # ------------------------------------------------------------------
    def set_cancel_runner(self, runner) -> None:
        """Designate the runner the status-bar Cancel button targets.

        Only runners whose work function polls ``cancelled()`` are passed here;
        otherwise a cancel request would have no safe checkpoint to act on.
        """
        self.cancel_runner = runner
        available = bool(
            runner is not None
            and self.controller.busy
            and getattr(runner, "is_running", False)
            and not getattr(runner, "cancel_requested", False)
        )
        self.operation_bar.set_cancel_available(available)

    def _on_cancel_clicked(self) -> None:
        runner = getattr(self, "cancel_runner", None)
        if runner is None:
            return
        # Prefer the page's own cancel flow so its UI text stays in sync.
        page = self.stack.currentWidget() if hasattr(self, "stack") else None
        if page is not None and hasattr(page, "cancel_batch"):
            page.cancel_batch()
        if not runner.request_cancel():
            # Batch pages manage their own event; if the runner has nothing
            # running, fall back to the page's handler only.
            self.operation_bar.set_cancel_available(False)
            return
        self.operation_bar.set_cancel_available(False)
        self.operation_bar.set_busy("Stopping after the current file…")
        self.controller.update(0, 0, "Stopping after the current file…")

    def _on_status_changed(self, text: str) -> None:
        if self.controller.busy:
            self.operation_bar.set_busy(text)
        elif text:
            self.operation_bar.set_idle(text)

    def _on_progress_changed(self, current: int, total: int) -> None:
        if self.controller.busy:
            self.operation_bar.set_busy(
                self.operation_bar.status_label.text(),
                current or None,
                total or None,
            )

    def _on_message(self, message: str, level: str) -> None:
        """Route feedback to exactly one channel.

        Final outcomes are shown in the persistent OperationBar while the page
        keeps its detailed inline Banner.  Only an immediate warning raised
        while another operation is still running uses the transient Toast,
        because at that moment the OperationBar is already showing progress.
        """
        if self.controller.busy:
            self.show_toast(message, level)
        else:
            self.operation_bar.set_message(message, level)

    def show_toast(self, message: str, level: str = "info") -> None:
        self.toast.show_toast(message, level)

    # ------------------------------------------------------------------
    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        if hasattr(self, "sidebar"):
            self.sidebar.setFixedWidth(240 if self.width() < 1200 else 264)
        if hasattr(self, "header") and self.header.layout() is not None:
            margin = 28 if self.width() < 1200 else 40
            self.header.layout().setContentsMargins(margin, 30, margin, 16)
        if hasattr(self, "toast"):
            self.toast._position()

    def closeEvent(self, event) -> None:  # type: ignore[override]
        if self.controller.busy:
            box = QMessageBox(self)
            box.setWindowTitle("Operation in progress")
            box.setIcon(QMessageBox.Icon.Warning)
            box.setTextFormat(Qt.TextFormat.PlainText)
            box.setText(
                "MetaClean is still processing an image. Closing now could interrupt a file "
                "operation. Wait for the current operation to finish before closing."
            )
            box.setStandardButtons(QMessageBox.StandardButton.Ok)
            box.exec()
            event.ignore()
            return
        if not self._wait_for_active_workers(5000):
            box = QMessageBox(self)
            box.setWindowTitle("Worker still finishing")
            box.setIcon(QMessageBox.Icon.Warning)
            box.setTextFormat(Qt.TextFormat.PlainText)
            box.setText(
                "A background worker is still finishing. MetaClean will not terminate it "
                "unsafely. Wait a moment and close the window again."
            )
            box.setStandardButtons(QMessageBox.StandardButton.Ok)
            box.exec()
            event.ignore()
            return
        super().closeEvent(event)

    def _wait_for_active_workers(self, timeout_ms: int = 5000) -> bool:
        """Wait for any still-finishing worker without terminating it.

        Covers page runners, report runners and nested workers such as the
        optional reverse-geocoding task held by the GPS card.
        """
        seen: set[int] = set()
        for page in self.pages.values():
            for runner in page.findChildren(TaskRunner):
                if id(runner) in seen:
                    continue
                seen.add(id(runner))
                if not runner.wait(timeout_ms):
                    return False
        return True


def _page_title(page: QWidget) -> str:
    return str(getattr(page, "title", "MetaClean"))


def _page_subtitle(page: QWidget) -> str:
    return str(getattr(page, "subtitle", ""))
