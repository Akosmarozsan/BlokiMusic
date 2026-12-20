"""Colours and Qt style sheet, taken from the approved GUI designs (dark + light)."""
from __future__ import annotations

DARK = {
    'bg': '#0E1014', 'side': '#13161C', 'panel': '#181C24', 'field': '#0E1014', 'border': '#262B36',
    'field_border': '#343B4A', 'text': '#E7EAF0', 'muted': '#9AA3B2', 'nav': '#AEB6C4', 'nav_active': '#1E2633',
    'accent': '#4C8DFF', 'on_accent': '#0B1220', 'secondary': '#2A3446', 'ok': '#3DD68C', 'warn': '#F5A524',
    'err': '#FF9B9B', 'warn_bg': '#2B2414', 'warn_text': '#FFD58A', 'err_bg': '#2A1C1F', 'thumb': '#232A36',
}
LIGHT = {
    'bg': '#F4F6FA', 'side': '#FFFFFF', 'panel': '#FFFFFF', 'field': '#F7F8FB', 'border': '#E1E5EC',
    'field_border': '#CBD2DD', 'text': '#141820', 'muted': '#566070', 'nav': '#3A4352', 'nav_active': '#E6EEFF',
    'accent': '#2F6FE4', 'on_accent': '#FFFFFF', 'secondary': '#E3E8F0', 'ok': '#16884F', 'warn': '#B26A00',
    'err': '#C53030', 'warn_bg': '#FFF4DC', 'warn_text': '#7A4B00', 'err_bg': '#FDECEC', 'thumb': '#E3E8F0',
}


def palette(theme: str) -> dict[str, str]:
    return LIGHT if theme == 'light' else DARK


def qss(theme: str = 'dark') -> str:
    c = palette(theme)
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
QLabel#fieldLabel {{ font-size: 9.5pt; }}
QLabel#chip {{ background: {c['secondary']}; color: {c['muted']}; border-radius: 10px; padding: 3px 10px; font-size: 9pt; }}
QLabel#siteChip {{ background: {c['err_bg']}; color: {c['err']}; border-radius: 10px; padding: 3px 10px;
    font-size: 9pt; font-weight: 600; }}
QLabel#thumb {{ background: {c['thumb']}; border-radius: 10px; color: {c['accent']}; font-size: 22pt; }}
QFrame#card {{ background: {c['panel']}; border: 1px solid {c['border']}; border-radius: 14px; }}
QFrame#banner {{ background: {c['warn_bg']}; border-radius: 10px; }}
QLabel#bannerText {{ color: {c['warn_text']}; }}
QLabel#errorText {{ color: {c['err']}; }}
QLineEdit, QComboBox, QSpinBox {{ background: {c['field']}; border: 1px solid {c['field_border']}; border-radius: 8px;
    padding: 0 12px; min-height: 40px; selection-background-color: {c['accent']}; }}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{ border: 1px solid {c['accent']}; }}
QLineEdit#urlEdit {{ min-height: 46px; font-size: 11pt; background: {c['panel']}; }}
QComboBox::drop-down {{ border: none; width: 28px; }}
QComboBox QAbstractItemView {{ background: {c['panel']}; border: 1px solid {c['border']};
    selection-background-color: {c['nav_active']}; selection-color: {c['text']}; }}
QComboBox:disabled, QLineEdit:disabled {{ color: {c['muted']}; }}
QPushButton {{ background: transparent; border: 1px solid {c['field_border']}; border-radius: 9px; padding: 0 16px;
    min-height: 40px; font-weight: 600; }}
QPushButton:hover {{ border-color: {c['accent']}; }}
QPushButton:disabled {{ color: {c['muted']}; border-color: {c['border']}; }}
QPushButton#primary {{ background: {c['accent']}; color: {c['on_accent']}; border: none; min-height: 46px;
    padding: 0 28px; font-weight: 700; font-size: 11pt; }}
QPushButton#primary:hover {{ background: {c['accent']}; border: 2px solid {c['text']}; }}
QPushButton#primary:disabled {{ background: {c['secondary']}; color: {c['muted']}; }}
QPushButton#secondary {{ background: {c['secondary']}; border: none; min-height: 46px; }}
QPushButton#danger {{ color: {c['err']}; border-color: {c['err_bg']}; min-height: 32px; padding: 0 12px; }}
QPushButton#small {{ min-height: 32px; padding: 0 12px; }}
QFrame#segment {{ background: {c['field']}; border-radius: 10px; }}
QPushButton#seg {{ border: none; border-radius: 8px; min-height: 38px; padding: 0 22px; color: {c['nav']}; }}
QPushButton#seg:checked {{ background: {c['accent']}; color: {c['on_accent']}; font-weight: 700; }}
QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator {{ width: 18px; height: 18px; border-radius: 4px; border: 1px solid {c['field_border']};
    background: {c['field']}; }}
QCheckBox::indicator:checked {{ background: {c['accent']}; border-color: {c['accent']}; }}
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
QListWidget#trackList::indicator:checked {{ background: {c['accent']}; border-color: {c['accent']}; }}
QHeaderView::section {{ background: {c['side']}; color: {c['muted']}; border: none;
    border-bottom: 1px solid {c['border']}; padding: 10px 8px; font-size: 9pt; font-weight: 600; }}
QProgressBar {{ background: {c['border']}; border: none; border-radius: 4px; max-height: 8px; min-height: 8px; }}
QProgressBar::chunk {{ background: {c['accent']}; border-radius: 4px; }}
QProgressBar[state="done"]::chunk {{ background: {c['ok']}; }}
QProgressBar[state="proc"]::chunk {{ background: {c['warn']}; }}
QProgressBar[state="err"]::chunk {{ background: {c['err']}; }}
QScrollArea {{ border: none; background: transparent; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QDialog#setupDialog {{ background: {c['side']}; }}
QLabel#brandIcon {{ color: {c['accent']}; font-size: 22pt; font-weight: 700; }}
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
