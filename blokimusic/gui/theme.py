"""Colours and Qt style sheet: BlokiMusic steel blue (#80A2BC) in three themes (dark, light, OLED black)."""
from __future__ import annotations

from .icons import asset_path

BRAND = '#80A2BC'   # RGB(128, 162, 188), the BlokiMusic colour

# accent      fills that carry text (primary button, chosen segment) - text on it: on_accent
# accent_line focus rings, ticked boxes, progress, active nav icon - at least 3:1 against the page
DARK = {
    'bg': '#0D1116', 'side': '#12171D', 'panel': '#171D24', 'field': '#0D1116', 'border': '#242C36',
    'field_border': '#323C48', 'text': '#E6ECF2', 'muted': '#97A5B4', 'nav': '#AAB7C4', 'nav_active': '#1C2733',
    'accent': BRAND, 'accent_hover': '#9DB9CF', 'accent_line': BRAND, 'on_accent': '#0B141C',
    'secondary': '#243140', 'ok': '#3DD68C', 'warn': '#F5A524', 'err': '#FF9B9B', 'warn_bg': '#2B2414',
    'warn_text': '#FFD58A', 'err_bg': '#2A1C1F', 'thumb': '#1F2A35', 'seg_bg': '#0D1116',
}
LIGHT = {
    'bg': '#F3F6F9', 'side': '#FFFFFF', 'panel': '#FFFFFF', 'field': '#F6F8FA', 'border': '#DEE4EA',
    'field_border': '#C5CFD9', 'text': '#121A22', 'muted': '#53606D', 'nav': '#36424F', 'nav_active': '#E4EDF4',
    'accent': BRAND, 'accent_hover': '#93B2C9', 'accent_line': '#4A7290', 'on_accent': '#0B141C',
    'secondary': '#E2E9EF', 'ok': '#15834C', 'warn': '#B26A00', 'err': '#C53030', 'warn_bg': '#FFF4DC',
    'warn_text': '#7A4B00', 'err_bg': '#FDECEC', 'thumb': '#E2E9EF', 'seg_bg': '#F6F8FA',
}
# true black for OLED screens: the pixels are off, cards are told apart by thin borders only
OLED = {
    'bg': '#000000', 'side': '#000000', 'panel': '#000000', 'field': '#000000', 'border': '#1D232A',
    'field_border': '#2E3741', 'text': '#E6ECF2', 'muted': '#8E9CAB', 'nav': '#A3B0BE', 'nav_active': '#111820',
    'accent': BRAND, 'accent_hover': '#9DB9CF', 'accent_line': BRAND, 'on_accent': '#000000',
    'secondary': '#161D25', 'ok': '#3DD68C', 'warn': '#F5A524', 'err': '#FF9B9B', 'warn_bg': '#1E1808',
    'warn_text': '#FFD58A', 'err_bg': '#1E1012', 'thumb': '#0E1318', 'seg_bg': '#0E1318',
}

PALETTES = {'dark': DARK, 'light': LIGHT, 'oled': OLED}
# (label in the Settings page, key), in the order shown
THEMES = (('Sötét', 'dark'), ('Világos', 'light'), ('OLED fekete', 'oled'))


def palette(theme: str) -> dict[str, str]:
    """Colours of a theme; an unknown name falls back to the default dark theme."""
    return PALETTES.get(theme, DARK)


def qss(theme: str = 'dark') -> str:
    c = palette(theme)
    tick = 'white' if c is LIGHT else 'dark'            # on accent_line
    up, down, check = (asset_path(f'{n}.svg').replace('\\', '/') for n in ('chevron-up', 'chevron-down', f'check-{tick}'))
    return f"""
* {{ font-family: "Segoe UI", "Inter", "Helvetica Neue", Arial, sans-serif; font-size: 10.5pt; color: {c['text']}; }}
QMainWindow, #root {{ background: {c['bg']}; }}
#sidebar {{ background: {c['side']}; border-right: 1px solid {c['border']}; }}
#brand {{ font-size: 14pt; font-weight: 700; }}
#engineInfo {{ color: {c['muted']}; font-size: 9pt; }}
QPushButton#nav {{ text-align: left; padding: 10px 12px; border: none; border-radius: 8px; color: {c['nav']};
    background: transparent; font-size: 10.5pt; }}
QPushButton#nav:hover {{ background: {c['nav_active']}; }}
QPushButton#nav:checked {{ background: {c['nav_active']}; color: {c['text']}; font-weight: 600; }}
QLabel#h1 {{ font-size: 19pt; font-weight: 700; }}
QLabel#h2 {{ font-size: 13pt; font-weight: 600; }}
QLabel#h3 {{ font-size: 11pt; font-weight: 600; }}
QLabel#muted, QLabel#fieldLabel {{ color: {c['muted']}; }}
QLabel#active {{ color: {c['accent_line']}; font-weight: 700; }}
QLabel#fieldLabel {{ font-size: 9.5pt; }}
QLabel#chip {{ background: {c['secondary']}; color: {c['muted']}; border-radius: 10px; padding: 3px 10px; font-size: 9pt; }}
QLabel#siteChip {{ background: {c['err_bg']}; color: {c['err']}; border-radius: 10px; padding: 3px 10px;
    font-size: 9pt; font-weight: 600; }}
QLabel#thumb {{ background: {c['thumb']}; border-radius: 10px; color: {c['accent_line']}; font-size: 22pt; }}
QFrame#card {{ background: {c['panel']}; border: 1px solid {c['border']}; border-radius: 14px; }}
QFrame#banner {{ background: {c['warn_bg']}; border-radius: 10px; }}
QLabel#bannerText {{ color: {c['warn_text']}; }}
QLabel#okText {{ color: {c['ok']}; }}
QLabel#warnText {{ color: {c['warn_text']}; }}
QPlainTextEdit#rawText {{ background: {c['field']}; border: 1px solid {c['field_border']}; border-radius: 8px;
    padding: 8px 10px; color: {c['muted']}; font-family: "Cascadia Mono", Consolas, "DejaVu Sans Mono", monospace; font-size: 9.5pt;
    selection-background-color: {c['accent_line']}; selection-color: {c['bg']}; }}
QFrame#videoNote {{ background: {c['warn_bg']}; border-radius: 10px; }}
QLabel#errorText {{ color: {c['err']}; }}
QLineEdit, QComboBox, QSpinBox {{ background: {c['field']}; border: 1px solid {c['field_border']}; border-radius: 8px;
    padding: 0 12px; min-height: 40px; selection-background-color: {c['accent_line']}; selection-color: {c['bg']}; }}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{ border: 1px solid {c['accent_line']}; }}
QLineEdit#urlEdit {{ min-height: 46px; font-size: 11pt; background: {c['panel']}; }}
QComboBox::drop-down {{ border: none; width: 32px; }}
QComboBox::down-arrow {{ image: url("{down}"); width: 12px; height: 12px; }}
QSpinBox {{ max-height: 40px; }}
QSpinBox::up-button, QSpinBox::down-button {{ background: transparent; border: none; width: 30px; }}
QSpinBox::up-button {{ subcontrol-position: top right; border-top-right-radius: 8px; padding-top: 4px; }}
QSpinBox::down-button {{ subcontrol-position: bottom right; border-bottom-right-radius: 8px; padding-bottom: 4px; }}
QSpinBox::up-button:hover, QSpinBox::down-button:hover {{ background: {c['nav_active']}; }}
QSpinBox::up-arrow {{ image: url("{up}"); width: 12px; height: 12px; }}
QSpinBox::down-arrow {{ image: url("{down}"); width: 12px; height: 12px; }}
QScrollBar:vertical {{ background: transparent; border: none; width: 14px; margin: 0; }}
QScrollBar:horizontal {{ background: transparent; border: none; height: 14px; margin: 0; }}
QScrollBar::handle {{ background: {c['field_border']}; margin: 4px; border-radius: 3px; }}
QScrollBar::handle:vertical {{ min-height: 44px; }}
QScrollBar::handle:horizontal {{ min-width: 44px; }}
QScrollBar::handle:hover, QScrollBar::handle:pressed {{ background: {c['muted']}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; border: none; background: none; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: none; }}
QComboBox QAbstractItemView {{ background: {c['panel']}; border: 1px solid {c['border']};
    selection-background-color: {c['nav_active']}; selection-color: {c['text']}; }}
QComboBox:disabled, QLineEdit:disabled {{ color: {c['muted']}; }}
QPushButton {{ background: transparent; border: 1px solid {c['field_border']}; border-radius: 9px; padding: 0 16px;
    min-height: 40px; font-weight: 600; }}
QPushButton:hover {{ border-color: {c['accent_line']}; }}
QPushButton:disabled {{ color: {c['muted']}; border-color: {c['border']}; }}
QPushButton#primary {{ background: {c['accent']}; color: {c['on_accent']}; border: none; min-height: 46px;
    padding: 0 28px; font-weight: 700; font-size: 11pt; }}
QPushButton#primary:hover {{ background: {c['accent_hover']}; }}
QPushButton#primary:disabled {{ background: {c['secondary']}; color: {c['muted']}; }}
QPushButton#secondary {{ background: {c['secondary']}; border: none; min-height: 46px; }}
QPushButton#danger {{ color: {c['err']}; border-color: {c['err_bg']}; min-height: 32px; padding: 0 12px; }}
QPushButton#filled {{ background: {c['secondary']}; border: 1px solid {c['accent_line']}; }}
QPushButton#small {{ min-height: 32px; padding: 0 12px; }}
QFrame#segment {{ background: {c['seg_bg']}; border-radius: 10px; }}
QPushButton#primarySmall {{ background: {c['accent']}; color: {c['on_accent']}; border: none; min-height: 32px;
    padding: 0 14px; font-weight: 700; }}
QPushButton#primarySmall:hover {{ background: {c['accent_hover']}; }}
QPushButton#link {{ border: none; min-height: 24px; padding: 0; color: {c['accent_line']}; text-decoration: underline; }}
QPushButton#link:hover {{ color: {c['text']}; }}
QPushButton#iconBtn {{ border: none; min-height: 30px; min-width: 30px; max-width: 30px; padding: 0; color: {c['muted']};
    font-size: 14pt; border-radius: 6px; }}
QPushButton#iconBtn:hover {{ color: {c['text']}; background: {c['nav_active']}; }}
QFrame#updateBar {{ background: {c['nav_active']}; border-radius: 10px; border-left: 3px solid {c['accent_line']}; }}
QFrame#clipOffer {{ background: {c['panel']}; border: 1px solid {c['border']}; border-radius: 10px; }}
QPushButton#segSmall {{ border: none; border-radius: 7px; min-height: 32px; padding: 0 14px; color: {c['text']}; }}
QPushButton#segSmall:checked {{ background: {c['accent']}; color: {c['on_accent']}; font-weight: 700; }}
QPushButton#segSmall:disabled {{ color: {c['muted']}; font-style: italic; }}
QPushButton#segSmall:checked:disabled {{ background: {c['secondary']}; color: {c['text']}; font-style: normal; }}
QPushButton#langChip {{ border: 1px solid {c['field_border']}; border-radius: 16px; min-height: 32px; padding: 0 14px;
    color: {c['nav']}; }}
QPushButton#langChip:checked {{ border-color: {c['accent_line']}; background: {c['nav_active']}; color: {c['text']}; }}
QPushButton#langChip:disabled {{ color: {c['muted']}; border-color: {c['border']}; background: transparent; }}
QPushButton#langMore {{ border: 1px dashed {c['field_border']}; border-radius: 16px; min-height: 32px; padding: 0 14px;
    color: {c['muted']}; }}
QPushButton#langMore::menu-indicator {{ width: 0; }}
QPushButton#seg {{ border: none; border-radius: 8px; min-height: 38px; padding: 0 22px; color: {c['nav']}; }}
QPushButton#seg:checked {{ background: {c['accent']}; color: {c['on_accent']}; font-weight: 700; }}
QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator {{ width: 18px; height: 18px; border-radius: 4px; border: 1px solid {c['field_border']};
    background: {c['field']}; }}
QCheckBox::indicator:checked {{ background: {c['accent_line']}; border-color: {c['accent_line']}; image: url("{check}"); }}
QCheckBox:disabled {{ color: {c['muted']}; }}
QCheckBox::indicator:checked:disabled {{ background: {c['muted']}; border-color: {c['muted']}; }}
QTableWidget {{ background: {c['panel']}; border: 1px solid {c['border']}; border-radius: 12px;
    gridline-color: transparent; alternate-background-color: {c['panel']}; }}
QTableWidget::item {{ border-bottom: 1px solid {c['border']}; padding: 6px; }}
QTableWidget::item:selected {{ background: {c['nav_active']}; color: {c['text']}; }}
QListWidget#trackList {{ background: {c['field']}; border: 1px solid {c['field_border']}; border-radius: 10px;
    padding: 4px; outline: none; }}
QListWidget#trackList::item {{ padding: 6px 8px; border-radius: 6px; }}
QListWidget#trackList::item:hover {{ background: {c['nav_active']}; }}
QListWidget#trackList::indicator {{ width: 18px; height: 18px; border-radius: 4px; border: 1px solid {c['field_border']};
    background: {c['panel']}; }}
QListWidget#trackList::indicator:checked {{ background: {c['accent_line']}; border-color: {c['accent_line']};
    image: url("{check}"); }}
QHeaderView {{ background: transparent; border: none; }}
QHeaderView::section {{ background: {c['side']}; color: {c['muted']}; border: none;
    border-bottom: 1px solid {c['border']}; padding: 10px 14px; font-size: 9pt; font-weight: 600; }}
QHeaderView::section:first {{ border-top-left-radius: 11px; }}
#queue QHeaderView::section:first {{ padding-left: 38px; }}
QHeaderView::section:last {{ border-top-right-radius: 11px; }}
QProgressBar {{ background: {c['border']}; border: none; border-radius: 4px; max-height: 8px; min-height: 8px; }}
QProgressBar::chunk {{ background: {c['accent_line']}; border-radius: 4px; }}
QProgressBar[state="done"]::chunk {{ background: {c['ok']}; }}
QProgressBar[state="proc"]::chunk {{ background: {c['warn']}; }}
QProgressBar[state="err"]::chunk {{ background: {c['err']}; }}
QProgressBar[state="paused"]::chunk {{ background: {c['muted']}; }}
QFrame#dropLine {{ background: {c['accent_line']}; border: none; border-radius: 1px; }}
QMenu {{ background: {c['panel']}; border: 1px solid {c['border']}; border-radius: 8px; padding: 4px; }}
QMenu::item {{ padding: 8px 20px; border-radius: 6px; }}
QMenu::item:selected {{ background: {c['nav_active']}; }}
QMenu::item:disabled {{ color: {c['muted']}; }}
QScrollArea {{ border: none; background: transparent; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QDialog#setupDialog {{ background: {c['side']}; }}
QScrollArea#leftOutList {{ background: {c['panel']}; border: 1px solid {c['border']}; border-radius: 12px; }}
QLabel#brandIcon {{ color: {c['accent_line']}; font-size: 22pt; font-weight: 700; }}
QLabel#step {{ background: {c['panel']}; color: {c['muted']}; border-radius: 8px; padding: 8px 12px; font-size: 9.5pt; }}
QLabel#step[state="now"] {{ background: {c['nav_active']}; color: {c['text']}; font-weight: 600; }}
QLabel#step[state="done"] {{ color: {c['ok']}; }}
QFrame#checkList {{ background: {c['panel']}; border: 1px solid {c['border']}; border-radius: 12px; }}
QFrame#checkRow {{ border-bottom: 1px solid {c['border']}; }}
QLabel#badgeOk, QLabel#badgeErr, QLabel#badgeWarn {{ border-radius: 12px; font-weight: 700; }}
QLabel#badgeOk {{ background: rgba(61,214,140,0.16); color: {c['ok']}; }}
QLabel#badgeErr {{ background: rgba(255,120,120,0.16); color: {c['err']}; }}
QLabel#badgeWarn {{ background: rgba(245,165,36,0.18); color: {c['warn']}; }}
QFrame#offer {{ background: {c['nav_active']}; border: 1px solid {c['field_border']}; border-radius: 12px; }}
QLabel#stepRow {{ color: {c['muted']}; font-size: 10.5pt; }}
QLabel#stepRow[state="now"] {{ color: {c['text']}; font-weight: 600; }}
QLabel#stepRow[state="done"] {{ color: {c['ok']}; }}
QLabel#errorBox {{ background: {c['err_bg']}; color: {c['err']}; border-radius: 10px; padding: 12px 16px; }}
QToolTip {{ background: {c['panel']}; color: {c['text']}; border: 1px solid {c['border']}; }}
"""
