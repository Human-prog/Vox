"""Reusable UI components for the Project Vox Admin Console.

All components draw their colors, typography, and spacing from `theme.py`
so the whole application shares one design system. Component logic is kept
thin — they are presentational shells that the console wires to backend
actions via signals/slots.
"""

from __future__ import annotations

from typing import Callable, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont, QTextCursor
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from vox.admin.theme import (
    ACCENT_PRIMARY,
    ACCENT_PRIMARY_HOVER,
    ACCENT_PRIMARY_PRESSED,
    BORDER,
    BG_ACTIVE,
    BG_CARD,
    BG_ELEVATED,
    BG_HOVER,
    BG_INPUT,
    BG_MAIN,
    BG_SIDEBAR,
    BORDER_RADIUS_MD,
    ERROR_DARK,
    FONT_SIZE_BODY,
    FONT_SIZE_CAPTION,
    FONT_SIZE_HEADING,
    FONT_SIZE_META,
    FONT_SIZE_SUBHEADING,
    FONT_WEIGHT_MEDIUM,
    FONT_WEIGHT_REGULAR,
    FONT_WEIGHT_SEMIBOLD,
    SPACE_LG,
    SPACE_MD,
    SPACE_SM,
    SPACE_XS,
    SUCCESS,
    TEXT_MUTED,
    TEXT_ON_ACCENT,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    WARNING,
)


# --------------------------------------------------------------------------- #
# Base helpers
# --------------------------------------------------------------------------- #
def _font(size: str, weight: str = FONT_WEIGHT_REGULAR) -> QFont:
    f = QFont()
    f.setPointSizeF(float(size.replace("px", "")))
    f.setWeight(QFont.Weight(int(weight)))
    return f


# --------------------------------------------------------------------------- #
# Sidebar navigation
# --------------------------------------------------------------------------- #
class NavItem(QPushButton):
    """A single navigation item in the sidebar. Checkable; active state is
    reflected via the :checked pseudo-state in the QSS."""

    def __init__(
        self,
        text: str,
        icon_text: str = "",
        page_id: str = "",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setCheckable(True)
        self.setObjectName("navItem")
        self.page_id = page_id
        self._icon = QLabel(icon_text)
        self._icon.setFixedWidth(22)
        self._icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._icon.setFont(_font(FONT_SIZE_BODY, FONT_WEIGHT_MEDIUM))
        self._text = QLabel(text)
        self._text.setFont(_font(FONT_SIZE_BODY, FONT_WEIGHT_MEDIUM))

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 0, 12, 0)
        layout.setSpacing(10)
        layout.addWidget(self._icon)
        layout.addWidget(self._text, 1)
        layout.addStretch()

    def setActive(self, active: bool) -> None:
        self.setChecked(active)


class NavSection(QWidget):
    """A labeled group of navigation items."""

    def __init__(
        self,
        title: str,
        items: list[NavItem],
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 10, 0)
        layout.setSpacing(6)

        title_lbl = QLabel(title)
        title_lbl.setObjectName("navSectionTitle")
        title_lbl.setFont(_font(FONT_SIZE_META, FONT_WEIGHT_SEMIBOLD))
        layout.addWidget(title_lbl)

        for item in items:
            layout.addWidget(item)

        layout.addStretch()


class SidebarNav(QFrame):
    """Left-hand vertical navigation: brand, sections, footer."""

    pageChanged = Signal(str)  # emits page_id

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("sidebar")
        self.setFixedWidth(250)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # ---- Brand ----
        brand = QFrame()
        brand_layout = QVBoxLayout(brand)
        brand_layout.setContentsMargins(18, 20, 14, 14)
        brand_layout.setSpacing(2)

        brand_name = QLabel("Vox")
        brand_name.setObjectName("brand")
        brand_name.setFont(_font(FONT_SIZE_HEADING, FONT_WEIGHT_SEMIBOLD))

        brand_sub = QLabel("Admin Console")
        brand_sub.setObjectName("brandSubtitle")
        brand_sub.setFont(_font(FONT_SIZE_META, FONT_WEIGHT_REGULAR))

        brand_layout.addWidget(brand_name)
        brand_layout.addWidget(brand_sub)
        layout.addWidget(brand)

        # ---- Sections (built by caller via add_section) ----
        self._section_container = QWidget()
        self._section_layout = QVBoxLayout(self._section_container)
        self._section_layout.setContentsMargins(0, 8, 0, 0)
        self._section_layout.setSpacing(0)
        layout.addWidget(self._section_container)

        layout.addStretch()

        # ---- Footer ----
        footer = QFrame()
        footer.setObjectName("sidebarFooter")
        footer_layout = QVBoxLayout(footer)
        footer_layout.setContentsMargins(18, 10, 14, 18)

        ver = QLabel("v1.0.0 · Local-first")
        ver.setObjectName("versionLabel")
        ver.setFont(_font(FONT_SIZE_META, FONT_WEIGHT_REGULAR))
        ver.setWordWrap(True)
        footer_layout.addWidget(ver)

        layout.addWidget(footer)

        self._items: dict[str, NavItem] = {}

    def add_section(self, title: str, items: list[tuple[str, str, str]]) -> None:
        """Add a nav section. items: list of (page_id, label, icon_text)."""
        nav_items = [NavItem(label, icon, pid) for pid, label, icon in items]
        section = NavSection(title, nav_items)
        self._section_layout.addWidget(section)
        for item in nav_items:
            self._items[item.page_id] = item
            item.clicked.connect(lambda checked, pid=item.page_id: self._on_item_clicked(pid))

    def _on_item_clicked(self, page_id: str) -> None:
        for pid, item in self._items.items():
            item.setActive(pid == page_id)
        self.pageChanged.emit(page_id)

    def set_active_page(self, page_id: str) -> None:
        for pid, item in self._items.items():
            item.setActive(pid == page_id)


# --------------------------------------------------------------------------- #
# Page header
# --------------------------------------------------------------------------- #
class PageHeader(QFrame):
    """Page title + optional subtitle + right-aligned action chips."""

    def __init__(
        self,
        title: str,
        subtitle: str = "",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("pageHeader")
        self.setFixedHeight(60)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(2)

        title_lbl = QLabel(title)
        title_lbl.setObjectName("pageTitle")
        title_lbl.setFont(_font(FONT_SIZE_HEADING, FONT_WEIGHT_SEMIBOLD))

        sub_lbl = QLabel(subtitle)
        sub_lbl.setObjectName("pageSubtitle")
        sub_lbl.setFont(_font(FONT_SIZE_SUBHEADING, FONT_WEIGHT_REGULAR))
        sub_lbl.setWordWrap(True)

        text_col.addWidget(title_lbl)
        text_col.addWidget(sub_lbl)

        layout.addLayout(text_col, 1)
        layout.addStretch()


# --------------------------------------------------------------------------- #
# Cards
# --------------------------------------------------------------------------- #
class DataCard(QFrame):
    """Stat card: large value + title + small caption."""

    def __init__(
        self,
        title: str,
        value: str,
        caption: str = "",
        value_color: str = ACCENT_PRIMARY,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("card")
        self.setFixedHeight(110)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(4)

        title_lbl = QLabel(title)
        title_lbl.setObjectName("cardTitle")
        title_lbl.setFont(_font(FONT_SIZE_CAPTION, FONT_WEIGHT_MEDIUM))
        title_lbl.setStyleSheet(f"color: {TEXT_SECONDARY};")

        value_lbl = QLabel(value)
        value_lbl.setObjectName("cardValue")
        value_lbl.setFont(_font("22px", FONT_WEIGHT_SEMIBOLD))
        value_lbl.setStyleSheet(f"color: {value_color};")

        cap_lbl = QLabel(caption)
        cap_lbl.setObjectName("cardCaption")
        cap_lbl.setFont(_font(FONT_SIZE_CAPTION, FONT_WEIGHT_REGULAR))
        cap_lbl.setStyleSheet(f"color: {TEXT_MUTED};")
        cap_lbl.setWordWrap(True)

        layout.addWidget(title_lbl)
        layout.addWidget(value_lbl)
        layout.addWidget(cap_lbl)
        layout.addStretch()

    def set_value(self, value: str) -> None:
        lbl = self.findChild(QLabel, "cardValue")
        if lbl is not None:
            lbl.setText(value)


class StatusBadge(QLabel):
    """Small colored status pill."""

    def __init__(
        self,
        text: str,
        kind: str = "neutral",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(text, parent)
        self.setFont(_font(FONT_SIZE_CAPTION, FONT_WEIGHT_MEDIUM))
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setFixedHeight(20)

        colors = {
            "ok": (ACCENT_PRIMARY, TEXT_ON_ACCENT),
            "warn": (WARNING, "#1E1E1E"),
            "error": (ERROR_DARK, TEXT_PRIMARY),
            "neutral": (BORDER, TEXT_SECONDARY),
        }
        bg, fg = colors.get(kind, colors["neutral"])
        self.setStyleSheet(
            f"QLabel {{ background-color: {bg}; color: {fg}; "
            f"border-radius: 10px; padding: 0 8px; }}"
        )


# --------------------------------------------------------------------------- #
# Section wrapper (styled group box)
# --------------------------------------------------------------------------- #
class SectionCard(QFrame):
    """A card-styled container with a section title. Use QVBoxLayout on it."""

    def __init__(
        self,
        title: str,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("card")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        title_lbl = QLabel(title)
        title_lbl.setFont(_font(FONT_SIZE_BODY, FONT_WEIGHT_SEMIBOLD))
        title_lbl.setStyleSheet(f"color: {TEXT_PRIMARY}; border: none; background: transparent;")
        layout.addWidget(title_lbl)

        self.content = QVBoxLayout()
        self.content.setContentsMargins(0, 6, 0, 0)
        self.content.setSpacing(8)
        layout.addLayout(self.content)

    def add_widget(self, widget: QWidget) -> None:
        self.content.addWidget(widget)

    def add_stretch(self) -> None:
        self.content.addStretch()


# --------------------------------------------------------------------------- #
# Styled button shortcuts
# --------------------------------------------------------------------------- #
class PrimaryButton(QPushButton):
    def __init__(self, text: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(text, parent)
        self.setObjectName("primary")


class SecondaryButton(QPushButton):
    def __init__(self, text: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(text, parent)
        self.setObjectName("secondary")


class DangerButton(QPushButton):
    def __init__(self, text: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(text, parent)
        self.setObjectName("danger")


class GhostButton(QPushButton):
    def __init__(self, text: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(text, parent)
        self.setObjectName("ghost")


# --------------------------------------------------------------------------- #
# Table
# --------------------------------------------------------------------------- #
class DataTable(QTableWidget):
    """Styled table with sensible defaults."""

    def __init__(
        self,
        columns: list[str],
        parent: Optional[QWidget] = None,
        stretch_last: bool = True,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("dataTable")
        self.setColumnCount(len(columns))
        self.setHorizontalHeaderLabels(columns)
        self.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch if stretch_last else QHeaderView.ResizeMode.Interactive
        )
        self.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.setAlternatingRowColors(False)
        self.verticalHeader().setVisible(False)
        self.setShowGrid(False)
        self.setSortingEnabled(False)

    def set_rows(self, rows: list[list[str]]) -> None:
        """Replace all rows with new data."""
        self.setRowCount(len(rows))
        for r, row_data in enumerate(rows):
            for c, val in enumerate(row_data):
                if c < self.columnCount():
                    self.setItem(r, c, QTableWidgetItem(str(val)))

    def append_row(self, row_data: list[str]) -> int:
        """Append a single row, return row index."""
        r = self.rowCount()
        self.insertRow(r)
        for c, val in enumerate(row_data):
            if c < self.columnCount():
                self.setItem(r, c, QTableWidgetItem(str(val)))
        return r

    def get_selected_row_data(self) -> list[str] | None:
        """Return data of the currently selected row, or None."""
        row = self.currentRow()
        if row < 0:
            return None
        return [self.item(row, c).text() if self.item(row, c) else "" for c in range(self.columnCount())]


# --------------------------------------------------------------------------- #
# Forms
# --------------------------------------------------------------------------- #
class FormInput(QLineEdit):
    """Styled single-line text input."""

    def __init__(
        self,
        placeholder: str = "",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("formInput")
        self.setPlaceholderText(placeholder)


class FormCombo(QComboBox):
    """Styled combo box."""

    def __init__(
        self,
        items: list[str] | None = None,
        editable: bool = False,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("formCombo")
        if items:
            self.addItems(items)
        self.setEditable(editable)


class FormCheckBox(QCheckBox):
    """Styled checkbox."""

    def __init__(
        self,
        text: str,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(text, parent)
        self.setObjectName("formCheckBox")


# --------------------------------------------------------------------------- #
# Text area / log viewer
# --------------------------------------------------------------------------- #
class LogViewer(QTextEdit):
    """Read-only log/text viewer with monospace font."""

    def __init__(
        self,
        max_lines: int = 1000,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("logViewer")
        self.setReadOnly(True)
        self.setLineWrapMode(QTextEdit.LineWrapMode.NoWrap)
        self._max_lines = max_lines

    def append_line(self, line: str) -> None:
        """Append a line, trimming to max_lines."""
        self.moveCursor(QTextCursor.MoveOperation.End)
        self.insertPlainText(line + "\n")
        # Trim if over limit
        doc = self.document()
        if doc.blockCount() > self._max_lines:
            cursor = QTextCursor(doc)
            cursor.movePosition(QTextCursor.MoveOperation.Start)
            cursor.movePosition(
                QTextCursor.MoveOperation.Down,
                QTextCursor.MoveMode.KeepAnchor,
                doc.blockCount() - self._max_lines,
            )
            cursor.removeSelectedText()

    def set_lines(self, lines: list[str]) -> None:
        """Replace all content."""
        self.setPlainText("\n".join(lines))
        self.moveCursor(QTextCursor.MoveOperation.End)


# --------------------------------------------------------------------------- #
# Progress / Level meter
# --------------------------------------------------------------------------- #
class LevelMeter(QProgressBar):
    """Horizontal level meter (0–1000 scale for audio)."""

    def __init__(
        self,
        max_value: int = 1000,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("levelMeter")
        self.setRange(0, max_value)
        self.setValue(0)
        self.setTextVisible(False)

    def set_level(self, level: float) -> None:
        """Set level from 0.0 to 1.0."""
        self.setValue(int(level * self.maximum()))

