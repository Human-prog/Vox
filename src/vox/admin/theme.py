"""Project Vox Admin Console — Design System.

Central place for all visual design tokens (colors, typography, spacing,
corner radii) plus the shared QSS stylesheet applied application-wide.

Design direction: Windows 11 Fluent Design, dark-first, minimal AI
productivity interface, teal as the primary recognizable identity.

All colors are hex strings consumed by `stylesheet()` and by individual
widgets that need programmatic color control.
"""

from __future__ import annotations

# --------------------------------------------------------------------------- #
# Color palette (dark-first)
# --------------------------------------------------------------------------- #
BG_MAIN = "#0F1720"        # Main background (near-black slate)
BG_SIDEBAR = "#141E27"     # Sidebar background
BG_CARD = "#1C2936"        # Card / elevated surface
BG_ELEVATED = "#233444"    # Slightly lighter elevated surface
BG_INPUT = "#16222E"       # Input field background
BG_HOVER = "#2A3D4F"       # Hover state
BG_ACTIVE = "#304A5E"      # Active / selected state

ACCENT_PRIMARY = "#2DD4BF"  # Teal — Vox brand identity
ACCENT_PRIMARY_HOVER = "#14B8A6"
ACCENT_PRIMARY_PRESSED = "#0D9488"
ACCENT_SECONDARY = "#60A5FA"  # Light blue accent

TEXT_PRIMARY = "#F1F5F9"    # Primary text
TEXT_SECONDARY = "#94A3B8"  # Secondary / muted text
TEXT_MUTED = "#64748B"      # Muted / placeholder text
TEXT_ON_ACCENT = "#064E3B"  # Text on top of accent (dark enough for contrast)

BORDER = "#334155"          # Borders between surfaces
BORDER_FOCUS = "#2DD4BF"    # Focus ring color
BORDER_INPUT = "#334155"    # Input border

SUCCESS = "#2DD4BF"
WARNING = "#E9B65B"
ERROR = "#EF4444"
ERROR_DARK = "#DC2626"      # For destructive action text

# --------------------------------------------------------------------------- #
# Typography
# --------------------------------------------------------------------------- #
FONT_FAMILY = "Segoe UI Variable, Segoe UI, sans-serif"

FONT_SIZE_HEADING = "16px"
FONT_SIZE_SUBHEADING = "13px"
FONT_SIZE_BODY = "13px"
FONT_SIZE_CAPTION = "11px"
FONT_SIZE_META = "10px"

FONT_WEIGHT_REGULAR = "400"
FONT_WEIGHT_MEDIUM = "500"
FONT_WEIGHT_SEMIBOLD = "600"
FONT_WEIGHT_BOLD = "700"

# --------------------------------------------------------------------------- #
# Spacing & sizing
# --------------------------------------------------------------------------- #
SPACE_XS = "6px"
SPACE_SM = "10px"
SPACE_MD = "16px"
SPACE_LG = "24px"
SPACE_XL = "32px"

BORDER_RADIUS_SM = "6px"
BORDER_RADIUS_MD = "10px"
BORDER_RADIUS_LG = "14px"

SIDEBAR_WIDTH = "250px"
SIDEBAR_ITEM_HEIGHT = "44px"
SIDEBAR_ICON_SIZE = "18px"

HEADER_HEIGHT = "60px"

# --------------------------------------------------------------------------- #
# Shared stylesheet
# --------------------------------------------------------------------------- #


def stylesheet() -> str:
    """Return the full QSS stylesheet for the Admin Console.

    Applied to the QApplication so every widget inherits the design system.
    Component-specific overrides can still be applied per-widget via
    setStyleSheet() — later rules win.
    """
    return f"""
    QWidget {{
        background-color: {BG_MAIN};
        color: {TEXT_PRIMARY};
        font-family: '{FONT_FAMILY}';
        font-size: {FONT_SIZE_BODY};
        font-weight: {FONT_WEIGHT_REGULAR};
        selection-background-color: {ACCENT_PRIMARY};
        selection-color: {TEXT_ON_ACCENT};
        border: none;
    }}

    QMainWindow, QDialog {{
        background-color: {BG_MAIN};
    }}

    /* -------------------------------------------------------------- Sidebar */
    QFrame#sidebar {{
        background-color: {BG_SIDEBAR};
        border-right: 1px solid {BORDER};
        border-top-left-radius: {BORDER_RADIUS_LG};
        border-bottom-left-radius: {BORDER_RADIUS_LG};
    }}

    QLabel#brand {{
        color: {TEXT_PRIMARY};
        font-size: 19px;
        font-weight: {FONT_WEIGHT_SEMIBOLD};
        padding-top: 4px;
        padding-bottom: 4px;
    }}

    QLabel#brandSubtitle {{
        color: {TEXT_MUTED};
        font-size: {FONT_SIZE_META};
        font-weight: {FONT_WEIGHT_REGULAR};
        margin-top: 2px;
    }}

    QPushButton#navItem {{
        background-color: transparent;
        color: {TEXT_SECONDARY};
        text-align: left;
        padding: 0 {SPACE_SM};
        border: none;
        border-radius: {BORDER_RADIUS_MD};
        min-height: {SIDEBAR_ITEM_HEIGHT};
        font-size: {FONT_SIZE_BODY};
        font-weight: {FONT_WEIGHT_MEDIUM};
        text-align: left;
    }}
    QPushButton#navItem:hover {{
        background-color: {BG_HOVER};
        color: {TEXT_PRIMARY};
    }}
    QPushButton#navItem:checked {{
        background-color: {ACCENT_PRIMARY};
        color: {TEXT_ON_ACCENT};
        font-weight: {FONT_WEIGHT_SEMIBOLD};
    }}
    QPushButton#navItem#navItem:checked:hover {{
        background-color: {ACCENT_PRIMARY_HOVER};
    }}

    QLabel#navSectionTitle {{
        color: {TEXT_MUTED};
        font-size: {FONT_SIZE_META};
        font-weight: {FONT_WEIGHT_SEMIBOLD};
        text-transform: uppercase;
        letter-spacing: 0.5px;
        padding-top: {SPACE_SM};
        padding-bottom: 4px;
    }}

    QFrame#sidebarFooter {{
        background-color: {BG_SIDEBAR};
        border-top: 1px solid {BORDER};
    }}

    QLabel#versionLabel {{
        color: {TEXT_MUTED};
        font-size: {FONT_SIZE_META};
        padding-top: 4px;
    }}

    /* -------------------------------------------------------------- Pages */
    QFrame#pageContainer {{
        background-color: {BG_MAIN};
    }}

    QLabel#pageTitle {{
        color: {TEXT_PRIMARY};
        font-size: {FONT_SIZE_HEADING};
        font-weight: {FONT_WEIGHT_SEMIBOLD};
        padding: 0;
    }}

    QLabel#pageSubtitle {{
        color: {TEXT_SECONDARY};
        font-size: {FONT_SIZE_BODY};
        padding-bottom: {SPACE_SM};
    }}

    /* -------------------------------------------------------------- Cards */
    QFrame#card {{
        background-color: {BG_CARD};
        border: 1px solid {BORDER};
        border-radius: {BORDER_RADIUS_MD};
    }}

    QFrame#card QLabel {{
        color: {TEXT_PRIMARY};
    }}

    QLabel#cardTitle {{
        color: {TEXT_PRIMARY};
        font-size: {FONT_SIZE_BODY};
        font-weight: {FONT_WEIGHT_MEDIUM};
    }}

    QLabel#cardValue {{
        color: {ACCENT_PRIMARY};
        font-size: 20px;
        font-weight: {FONT_WEIGHT_SEMIBOLD};
    }}

    QLabel#cardCaption {{
        color: {TEXT_MUTED};
        font-size: {FONT_SIZE_CAPTION};
    }}

    /* -------------------------------------------------------------- Group boxes */
    QGroupBox {{
        background-color: {BG_CARD};
        border: 1px solid {BORDER};
        border-radius: {BORDER_RADIUS_MD};
        margin-top: 14px;
        padding-top: 14px;
        font-size: {FONT_SIZE_BODY};
        font-weight: {FONT_WEIGHT_SEMIBOLD};
        color: {TEXT_PRIMARY};
    }}

    QGroupBox::title {{
        subcontrol-origin: margin;
        left: 12px;
        padding: 0 8px 0 8px;
        color: {TEXT_SECONDARY};
    }}

    /* -------------------------------------------------------------- Buttons */
    QPushButton#primary {{
        background-color: {ACCENT_PRIMARY};
        color: {TEXT_ON_ACCENT};
        border: none;
        border-radius: {BORDER_RADIUS_MD};
        padding: {SPACE_SM} {SPACE_MD};
        font-size: {FONT_SIZE_BODY};
        font-weight: {FONT_WEIGHT_MEDIUM};
        min-height: 34px;
    }}
    QPushButton#primary:hover {{
        background-color: {ACCENT_PRIMARY_HOVER};
    }}
    QPushButton#primary:pressed {{
        background-color: {ACCENT_PRIMARY_PRESSED};
    }}
    QPushButton#primary:disabled {{
        background-color: #334155;
        color: {TEXT_MUTED};
    }}

    QPushButton#secondary {{
        background-color: {BG_ELEVATED};
        color: {TEXT_PRIMARY};
        border: 1px solid {BORDER};
        border-radius: {BORDER_RADIUS_MD};
        padding: {SPACE_SM} {SPACE_MD};
        font-size: {FONT_SIZE_BODY};
        font-weight: {FONT_WEIGHT_MEDIUM};
        min-height: 34px;
    }}
    QPushButton#secondary:hover {{
        background-color: {BG_HOVER};
        border-color: {ACCENT_PRIMARY};
    }}

    QPushButton#danger {{
        background-color: transparent;
        color: {ERROR_DARK};
        border: 1px solid {ERROR_DARK};
        border-radius: {BORDER_RADIUS_MD};
        padding: {SPACE_SM} {SPACE_MD};
        font-size: {FONT_SIZE_BODY};
        font-weight: {FONT_WEIGHT_MEDIUM};
        min-height: 34px;
    }}
    QPushButton#danger:hover {{
        background-color: {ERROR_DARK};
        color: {TEXT_PRIMARY};
        border-color: {ERROR_DARK};
    }}

    QPushButton#ghost {{
        background-color: transparent;
        color: {TEXT_SECONDARY};
        border: 1px solid transparent;
        border-radius: {BORDER_RADIUS_MD};
        padding: {SPACE_SM} {SPACE_MD};
        font-size: {FONT_SIZE_BODY};
    }}
    QPushButton#ghost:hover {{
        background-color: {BG_HOVER};
        color: {TEXT_PRIMARY};
        border-color: {BORDER};
    }}

    /* -------------------------------------------------------------- Inputs */
    QLineEdit, QComboBox, QSpinBox {{
        background-color: {BG_INPUT};
        color: {TEXT_PRIMARY};
        border: 1px solid {BORDER_INPUT};
        border-radius: {BORDER_RADIUS_MD};
        padding: 6px 10px;
        font-size: {FONT_SIZE_BODY};
        min-height: 32px;
    }}
    QLineEdit:focus, QComboBox:focus {{
        border-color: {BORDER_FOCUS};
    }}
    QLineEdit::placeholder, QComboBox::placeholder {{
        color: {TEXT_MUTED};
    }}

    QComboBox::drop-down {{
        border: none;
        width: 20px;
    }}
    QComboBox::down-arrow {{
        image: none;
        border: none;
        width: 0;
        height: 0;
        border-left: 4px solid transparent;
        border-right: 4px solid transparent;
        border-top: 6px solid {TEXT_SECONDARY};
        margin-right: 8px;
    }}

    QCheckBox {{
        color: {TEXT_PRIMARY};
        spacing: 8px;
    }}
    QCheckBox::indicator {{
        width: 18px;
        height: 18px;
        border: 1px solid {BORDER_INPUT};
        border-radius: 4px;
        background-color: {BG_INPUT};
    }}
    QCheckBox::indicator:checked {{
        background-color: {ACCENT_PRIMARY};
        border-color: {ACCENT_PRIMARY};
        image: none;
    }}

    /* -------------------------------------------------------------- Tables */
    QTableWidget {{
        background-color: {BG_CARD};
        color: {TEXT_PRIMARY};
        border: 1px solid {BORDER};
        border-radius: {BORDER_RADIUS_MD};
        gridline-color: {BORDER};
        font-size: {FONT_SIZE_BODY};
    }}
    QTableWidget::item {{
        padding: 8px 10px;
        border-bottom: 1px solid {BORDER};
    }}
    QTableWidget::item:selected {{
        background-color: {ACCENT_PRIMARY};
        color: {TEXT_ON_ACCENT};
    }}
    QTableWidget::item:hover {{
        background-color: {BG_HOVER};
    }}
    QHeaderView::section {{
        background-color: {BG_ELEVATED};
        color: {TEXT_SECONDARY};
        font-size: {FONT_SIZE_CAPTION};
        font-weight: {FONT_WEIGHT_MEDIUM};
        text-transform: uppercase;
        letter-spacing: 0.5px;
        padding: 8px 10px;
        border: none;
        border-bottom: 1px solid {BORDER};
        border-right: 1px solid {BORDER};
    }}
    QHeaderView::section:last {{
        border-right: none;
    }}

    /* -------------------------------------------------------------- Text */
    QTextEdit, QPlainTextEdit {{
        background-color: {BG_INPUT};
        color: {TEXT_PRIMARY};
        border: 1px solid {BORDER_INPUT};
        border-radius: {BORDER_RADIUS_MD};
        padding: 8px;
        font-family: 'Consolas', 'Cascadia Code', monospace;
        font-size: {FONT_SIZE_CAPTION};
    }}
    QTextEdit:focus {{
        border-color: {BORDER_FOCUS};
    }}

    /* -------------------------------------------------------------- Progress */
    QProgressBar {{
        background-color: {BG_INPUT};
        border: 1px solid {BORDER_INPUT};
        border-radius: {BORDER_RADIUS_MD};
        text-align: center;
        color: {TEXT_PRIMARY};
        font-size: {FONT_SIZE_CAPTION};
    }}
    QProgressBar::chunk {{
        background-color: {ACCENT_PRIMARY};
        border-radius: {BORDER_RADIUS_MD};
    }}

    /* -------------------------------------------------------------- Scrollbars */
    QScrollBar:vertical {{
        background-color: {BG_MAIN};
        width: 10px;
        border: none;
        border-radius: 5px;
    }}
    QScrollBar::handle:vertical {{
        background-color: {BORDER};
        min-height: 24px;
        border-radius: 5px;
    }}
    QScrollBar::handle:vertical:hover {{
        background-color: {TEXT_MUTED};
    }}
    QScrollBar:horizontal {{
        background-color: {BG_MAIN};
        height: 10px;
        border: none;
        border-radius: 5px;
    }}
    QScrollBar::handle:horizontal {{
        background-color: {BORDER};
        min-width: 24px;
        border-radius: 5px;
    }}

    /* -------------------------------------------------------------- Dialogs */
    QMessageBox {{
        background-color: {BG_MAIN};
        color: {TEXT_PRIMARY};
        font-size: {FONT_SIZE_BODY};
    }}
    QMessageBox QPushButton {{
        min-width: 80px;
        min-height: 30px;
    }}
    QLabel#muted {{
        color: {TEXT_MUTED};
        font-size: {FONT_SIZE_CAPTION};
    }}
    """


# Convenience token exports so components can reference colors programmatically.
__all__ = [
    "BG_MAIN", "BG_SIDEBAR", "BG_CARD", "BG_ELEVATED", "BG_INPUT",
    "BG_HOVER", "BG_ACTIVE",
    "ACCENT_PRIMARY", "ACCENT_PRIMARY_HOVER", "ACCENT_PRIMARY_PRESSED",
    "ACCENT_SECONDARY",
    "TEXT_PRIMARY", "TEXT_SECONDARY", "TEXT_MUTED", "TEXT_ON_ACCENT",
    "BORDER", "BORDER_FOCUS", "BORDER_INPUT",
    "SUCCESS", "WARNING", "ERROR", "ERROR_DARK",
    "FONT_FAMILY", "FONT_SIZE_HEADING", "FONT_SIZE_SUBHEADING", "FONT_SIZE_BODY",
    "FONT_SIZE_CAPTION", "FONT_SIZE_META",
    "FONT_WEIGHT_REGULAR", "FONT_WEIGHT_MEDIUM", "FONT_WEIGHT_SEMIBOLD",
    "FONT_WEIGHT_BOLD",
    "SPACE_XS", "SPACE_SM", "SPACE_MD", "SPACE_LG", "SPACE_XL",
    "BORDER_RADIUS_SM", "BORDER_RADIUS_MD", "BORDER_RADIUS_LG",
    "SIDEBAR_WIDTH", "SIDEBAR_ITEM_HEIGHT", "SIDEBAR_ICON_SIZE", "HEADER_HEIGHT",
    "stylesheet",
]
