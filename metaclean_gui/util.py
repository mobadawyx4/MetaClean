"""Small display and dialog helpers for the desktop UI."""

from __future__ import annotations

import os
import tempfile
import time
from collections import OrderedDict
from pathlib import Path
from typing import Iterable

from PySide6.QtCore import QSize, QStandardPaths, QUrl, Qt
from PySide6.QtGui import QDesktopServices, QImageReader, QPixmap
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


def default_dialog_directory() -> str:
    """Start file dialogs in Pictures, then Downloads, then the home folder."""
    for location in (
        QStandardPaths.StandardLocation.PicturesLocation,
        QStandardPaths.StandardLocation.DownloadLocation,
    ):
        value = QStandardPaths.writableLocation(location)
        if value and Path(value).is_dir():
            return value
    return str(Path.home())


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
_CLIPBOARD_PREFIX = "clipboard-"


def _private_cache_base() -> Path:
    """Return a writable per-user cache directory, cross-platform.

    ``QStandardPaths`` resolves to ``~/.cache`` on Linux and the proper
    ``AppData/Local`` location on Windows.  If it is unavailable, fall back to
    a home-relative directory so the clipboard import path never depends on a
    hard-coded Unix location.
    """
    candidate = QStandardPaths.writableLocation(
        QStandardPaths.StandardLocation.CacheLocation
    )
    if candidate:
        return Path(candidate) / "metaclean"
    return Path.home() / ".cache" / "metaclean"


def clipboard_temp_dir() -> Path:
    """Return a private per-user directory for clipboard image imports."""
    base = _private_cache_base()
    try:
        base.mkdir(parents=True, exist_ok=True)
        os.chmod(base, 0o700)
    except OSError:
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


def is_clipboard_temp_path(path: str | os.PathLike[str] | None) -> bool:
    """Return True when *path* lives inside the clipboard import directory.

    Symlinks are rejected instead of followed so a link cannot make an
    unrelated file look like a cleanup candidate or a clipboard source.
    """
    if not path:
        return False
    try:
        candidate = Path(path)
        if candidate.is_symlink():
            return False
        directory = clipboard_temp_dir().resolve()
        resolved = candidate.resolve(strict=False)
        return directory == resolved.parent or directory in resolved.parents
    except (OSError, RuntimeError, ValueError):
        return False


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
    fd, tmp_name = tempfile.mkstemp(
        prefix=_CLIPBOARD_PREFIX, suffix=".png", dir=str(directory)
    )
    tmp_path = Path(tmp_name)
    try:
        if hasattr(os, "fchmod"):
            try:
                os.fchmod(fd, 0o600)
            except OSError:
                pass
        try:
            os.chmod(tmp_path, 0o600)
        except OSError:
            pass
    finally:
        # The descriptor is closed on every path, including permission errors.
        try:
            os.close(fd)
        except OSError:
            pass

    # Save through Qt, then enforce permissions again.  The descriptor above is
    # already closed so Windows can replace the placeholder file safely.
    if not image.save(str(tmp_path), "PNG"):
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        return None
    try:
        os.chmod(tmp_path, 0o600)
    except OSError:
        pass
    return tmp_path


def cleanup_clipboard_temp_files(max_age_hours: int = 24) -> None:
    """Best-effort cleanup of old clipboard imports. Never raises.

    Only files that MetaClean itself creates (``clipboard-*.png`` inside its
    private clipboard directory, regular files, not symlinks) are considered.
    User-generated cleaned outputs and unrelated files are never touched.
    """
    try:
        directory = clipboard_temp_dir()
        resolved_directory = directory.resolve()
        cutoff = time.time() - max_age_hours * 3600
        with os.scandir(directory) as entries:
            for entry in entries:
                try:
                    name = entry.name
                    if not (
                        name.startswith(_CLIPBOARD_PREFIX)
                        and name.endswith(".png")
                        and len(name) > len(_CLIPBOARD_PREFIX) + len(".png")
                    ):
                        continue
                    # Never follow a symlink: unlink only a regular file that is
                    # a direct child of the private clipboard directory.
                    if entry.is_symlink() or not entry.is_file(follow_symlinks=False):
                        continue
                    parent = Path(entry.path).resolve(strict=False).parent
                    if parent != resolved_directory:
                        continue
                    info = entry.stat(follow_symlinks=False)
                    # The "private mode" guard is POSIX-only: on Windows
                    # ``os.chmod`` only toggles the read-only bit, so a
                    # clipboard file never reports ``0o077 == 0`` and would be
                    # leaked forever.  The name, direct-child, regular-file and
                    # age checks above still prevent deleting user data.
                    if os.name != "posix" or (info.st_mode & 0o077) == 0:
                        if info.st_mtime < cutoff:
                            os.unlink(entry.path)
                except (OSError, ValueError):
                    continue
    except (OSError, RuntimeError, ValueError):
        return


# ----------------------------------------------------------------------
# Cached, scaled image previews
# ----------------------------------------------------------------------

_PREVIEW_CACHE: "OrderedDict[tuple[str, int, int, int, int], QPixmap]" = OrderedDict()
_PREVIEW_CACHE_LIMIT = 24


def scaled_preview_pixmap(
    path: str | os.PathLike[str] | None, width: int, height: int
) -> QPixmap:
    """Decode only a thumbnail-sized image for previews.

    ``QImageReader`` is asked for a scaled decode, so a large photo is never
    fully decoded on the GUI thread just to fill a small preview.  The result
    is cached by path, modification time, size and target dimensions.
    """
    if not path:
        return QPixmap()
    target_w = max(32, int(width))
    target_h = max(32, int(height))
    try:
        info = Path(path).stat()
        key = (str(Path(path)), info.st_mtime_ns, info.st_size, target_w, target_h)
    except OSError:
        return QPixmap()

    cached = _PREVIEW_CACHE.get(key)
    if cached is not None:
        _PREVIEW_CACHE.move_to_end(key)
        return cached

    reader = QImageReader(str(path))
    reader.setAutoTransform(True)
    source = reader.size()
    if source.isValid() and source.width() > 0 and source.height() > 0:
        scaled = source.scaled(
            QSize(target_w, target_h), Qt.AspectRatioMode.KeepAspectRatio
        )
        if scaled.isValid():
            reader.setScaledSize(scaled)
    image = reader.read()
    pixmap = QPixmap.fromImage(image) if not image.isNull() else QPixmap()
    if not pixmap.isNull():
        _PREVIEW_CACHE[key] = pixmap
        while len(_PREVIEW_CACHE) > _PREVIEW_CACHE_LIMIT:
            _PREVIEW_CACHE.popitem(last=False)
    return pixmap


def clear_preview_cache() -> None:
    """Drop cached thumbnails (used by tests and after theme changes)."""
    _PREVIEW_CACHE.clear()
