"""Small display and dialog helpers for the desktop UI."""

from __future__ import annotations

import os
import tempfile
import time
from pathlib import Path
from typing import Iterable

from PySide6.QtCore import QSize, QUrl, Qt
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from modules.report_redaction import ReportRedactor
from modules.safe_display import sanitize_text

from metaclean_gui import icons, theme


def repolish(widget: QWidget) -> None:
    """Refresh a widget after a dynamic property used by QSS changes."""
    style = widget.style()
    if style is not None:
        style.unpolish(widget)
        style.polish(widget)
    widget.update()


def set_property(widget: QWidget, name: str, value: object) -> None:
    if widget.property(name) != value:
        widget.setProperty(name, value)
        repolish(widget)


def basename(path: str | Path | None) -> str:
    if not path:
        return "—"
    try:
        return Path(path).name or str(path)
    except (OSError, ValueError):
        return str(path)


def parent_name(path: str | Path | None) -> str:
    if not path:
        return ""
    try:
        return Path(path).parent.name
    except (OSError, ValueError):
        return ""


def safe_error_text(exc: BaseException | str, limit: int = 1400) -> str:
    """Scrub home/temp paths and PII from an error before displaying it.

    The GUI does not write logs, but backend exceptions can contain absolute
    paths.  This keeps dialogs useful while avoiding unnecessary path exposure.
    """
    text = str(exc).strip() or exc.__class__.__name__
    try:
        text = ReportRedactor().scrub_text(text)
    except Exception:
        pass
    text = " ".join(text.split())
    text = sanitize_text(text, limit=limit, preserve_newlines=False)
    return text


def scrub_paths(text: str | None) -> str:
    """Scrub recognisable home/temp paths and contact details from free text.

    Unlike :func:`safe_error_text`, this preserves the original spacing and
    line structure, so warnings and limitations remain readable.
    """
    if not text:
        return ""
    try:
        scrubbed = ReportRedactor().scrub_text(str(text))
    except Exception:
        scrubbed = str(text)
    return sanitize_text(scrubbed, preserve_newlines=True)


def human_list(values: Iterable[str], empty: str = "—") -> str:
    items = [str(v) for v in values if str(v).strip()]
    return ", ".join(items) if items else empty


def open_in_file_manager(path: str | Path) -> bool:
    target = Path(path)
    if target.is_file():
        target = target.parent
    if not target.exists():
        return False
    return QDesktopServices.openUrl(QUrl.fromLocalFile(str(target)))


class ConfirmDialog(QDialog):
    """Plain-text confirmation dialog.

    A custom dialog is used instead of QMessageBox so that filenames, paths and
    other backend-provided details can never be interpreted as rich text.
    """

    def __init__(
        self,
        parent: QWidget | None,
        title: str,
        message: str,
        *,
        details: str = "",
        confirm_text: str = "Continue",
        cancel_text: str = "Cancel",
        danger: bool = False,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        self.setMinimumWidth(560)
        self.setWindowIcon(icons.app_icon())

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(10)
        layout.addWidget(label(title, "sectionTitle"))
        layout.addWidget(label(message, "muted", wrap=True))
        if details:
            detail_view = QPlainTextEdit()
            detail_view.setReadOnly(True)
            detail_view.setPlainText(details)
            detail_view.setMaximumHeight(170)
            detail_view.setMinimumHeight(90)
            layout.addWidget(detail_view)
        layout.addSpacing(4)
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addStretch(1)
        cancel = button(cancel_text, variant="ghost")
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        confirm = button(confirm_text, variant="danger" if danger else "primary")
        confirm.clicked.connect(self.accept)
        buttons.addWidget(confirm)
        layout.addLayout(buttons)
        cancel.setDefault(True)
        confirm.setAutoDefault(False)
        self._confirmed = False

    def accept(self) -> None:  # type: ignore[override]
        self._confirmed = True
        super().accept()

    @property
    def confirmed(self) -> bool:
        return self._confirmed


def ask_confirm(
    parent: QWidget | None,
    title: str,
    message: str,
    *,
    details: str = "",
    confirm_text: str = "Continue",
    cancel_text: str = "Cancel",
    danger: bool = False,
) -> bool:
    """Blocking plain-text confirmation for destructive or sensitive actions."""
    dialog = ConfirmDialog(
        parent,
        title,
        message,
        details=details,
        confirm_text=confirm_text,
        cancel_text=cancel_text,
        danger=danger,
    )
    dialog.exec()
    return dialog.confirmed


def clear_layout(layout: QLayout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        if item is None:
            continue
        widget = item.widget()
        child = item.layout()
        if widget is not None:
            widget.setParent(None)
            widget.deleteLater()
        elif child is not None:
            clear_layout(child)


def separator() -> QFrame:
    line = QFrame()
    line.setObjectName("separator")
    line.setFrameShape(QFrame.Shape.NoFrame)
    line.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    line.setFixedHeight(1)
    return line


def button(
    text: str,
    icon=None,
    variant: str | None = None,
    *,
    tooltip: str = "",
) -> QPushButton:
    control = QPushButton(text)
    if icon is not None:
        control.setIcon(icon)
    if variant:
        control.setProperty("variant", variant)
    if tooltip:
        control.setToolTip(tooltip)
    control.setCursor(Qt.CursorShape.PointingHandCursor)
    return control


def _role_color(role: str) -> str:
    t = theme.current_theme()
    return {
        "primary": t.primary_text,
        "text": t.text,
        "muted": t.muted,
        "faint": t.faint,
        "white": "#FFFFFF",
        "onPrimary": "#17130A",
        "success": t.success,
        "warning": t.warning,
        "danger": t.danger,
        "info": t.info,
    }.get(role, t.text)


def _refresh_theme_icon(widget: QWidget) -> None:
    name = widget.property("themeIconName")
    if not name:
        return
    role = str(widget.property("themeIconRole") or "text")
    size = int(widget.property("themeIconSize") or 16)
    color = _role_color(role)
    if isinstance(widget, QPushButton):
        widget.setIcon(icons.icon(str(name), color, size))
        widget.setIconSize(QSize(size, size))
    elif isinstance(widget, QLabel):
        widget.setPixmap(icons.icon(str(name), color, size).pixmap(size, size))


def set_themed_icon(widget: QWidget, name: str, role: str = "text", size: int = 16) -> None:
    """Attach a theme-aware icon to a QLabel or QPushButton."""
    widget.setProperty("themeIconName", name)
    widget.setProperty("themeIconRole", role)
    widget.setProperty("themeIconSize", int(size))
    _refresh_theme_icon(widget)


def themed_icon_label(name: str, size: int = 18, role: str = "primary") -> QLabel:
    control = QLabel()
    control.setProperty("themeIconName", name)
    control.setProperty("themeIconRole", role)
    control.setProperty("themeIconSize", int(size))
    _refresh_theme_icon(control)
    return control


def themed_button(
    text: str,
    icon_name: str,
    *,
    role: str = "white",
    size: int = 16,
    variant: str | None = None,
    tooltip: str = "",
) -> QPushButton:
    control = button(text, variant=variant, tooltip=tooltip)
    set_themed_icon(control, icon_name, role, size)
    return control


def refresh_themed_icons(root: QWidget) -> None:
    """Regenerate every registered icon after a theme change."""
    _refresh_theme_icon(root)
    for child in root.findChildren(QWidget):
        _refresh_theme_icon(child)


def label(text: str = "", object_name: str | None = None, *,
          plain: bool = True, wrap: bool = False) -> QLabel:
    control = QLabel(text)
    if object_name:
        control.setObjectName(object_name)
    if plain:
        control.setTextFormat(Qt.TextFormat.PlainText)
    control.setWordWrap(wrap)
    return control


def hbox(*widgets: QWidget, spacing: int = 10, margins: tuple[int, int, int, int] = (0, 0, 0, 0)) -> QHBoxLayout:
    layout = QHBoxLayout()
    layout.setContentsMargins(*margins)
    layout.setSpacing(spacing)
    for widget in widgets:
        layout.addWidget(widget)
    return layout


def vbox(*widgets: QWidget, spacing: int = 10, margins: tuple[int, int, int, int] = (0, 0, 0, 0)) -> QVBoxLayout:
    layout = QVBoxLayout()
    layout.setContentsMargins(*margins)
    layout.setSpacing(spacing)
    for widget in widgets:
        layout.addWidget(widget)
    return layout


# ----------------------------------------------------------------------
# Clipboard / secure temporary image import
# ----------------------------------------------------------------------

_CLIPBOARD_DIR_NAME = "metaclean-clipboard"


def clipboard_temp_dir() -> Path:
    """Return a private per-user directory for clipboard image imports."""
    base = Path.home() / ".cache" / "metaclean"
    try:
        base.mkdir(parents=True, exist_ok=True)
        os.chmod(base, 0o700)
    except OSError:
        import tempfile

        suffix = f"-{os.getuid()}" if hasattr(os, "getuid") else ""
        base = Path(tempfile.gettempdir()) / f"metaclean-cache{suffix}"
        base.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(base, 0o700)
        except OSError:
            pass
    path = base / _CLIPBOARD_DIR_NAME
    path.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path, 0o700)
    except OSError:
        pass
    return path


def save_clipboard_image() -> Path | None:
    """Save clipboard image data to a secure temporary PNG file.

    Returns the file path, or None when the clipboard does not contain a usable
    image.  Only actual image pixel data is accepted; text, HTML and URLs are
    ignored.  The generated filename is application-controlled.

    Reliability notes:
    - ``QClipboard.image()`` is attempted even when ``QMimeData.hasImage()`` is
      false.  Several Linux clipboard managers advertise ``image/png`` through
      formats without setting that convenience flag.
    - ``QClipboard.pixmap()`` and ``QMimeData.imageData()`` are used as
      fallbacks for applications that expose a pixmap rather than a QImage.
    """
    from PySide6.QtGui import QGuiApplication, QImage

    app = QGuiApplication.instance()
    if app is None:
        return None
    clipboard = QGuiApplication.clipboard()
    if clipboard is None:
        return None

    image = QImage()
    # Primary path: ask QClipboard directly.  Do not gate this on hasImage().
    try:
        data = clipboard.image()
        if isinstance(data, QImage) and not data.isNull():
            image = data
    except Exception:
        pass

    if image.isNull():
        try:
            pixmap = clipboard.pixmap()
            if pixmap is not None and not pixmap.isNull():
                image = pixmap.toImage()
        except Exception:
            pass

    if image.isNull():
        try:
            mime = clipboard.mimeData()
            data = mime.imageData() if mime is not None else None
            if isinstance(data, QImage) and not data.isNull():
                image = data
        except Exception:
            pass

    if image.isNull() or image.width() <= 0 or image.height() <= 0:
        return None

    directory = clipboard_temp_dir()
    fd, tmp_name = tempfile.mkstemp(prefix="clipboard-", suffix=".png", dir=str(directory))
    tmp_path = Path(tmp_name)
    try:
        _os.fchmod(fd, 0o600)
    except Exception:
        try:
            _os.chmod(tmp_path, 0o600)
        except Exception:
            pass
    try:
        _os.close(fd)
    except Exception:
        pass

    # Save through Qt, then enforce permissions again.
    if not image.save(str(tmp_path), "PNG"):
        try:
            tmp_path.unlink(missing_ok=True)
        except Exception:
            pass
        return None
    try:
        _os.chmod(tmp_path, 0o600)
    except Exception:
        pass
    return tmp_path


def cleanup_clipboard_temp_files(max_age_hours: int = 24) -> None:
    """Best-effort cleanup of old clipboard imports. Never raises."""
    try:
        directory = clipboard_temp_dir()
        cutoff = time.time() - max_age_hours * 3600
        for child in directory.iterdir():
            try:
                if child.is_file() and child.stat().st_mtime < cutoff:
                    child.unlink(missing_ok=True)
            except Exception:
                pass
    except Exception:
        return
