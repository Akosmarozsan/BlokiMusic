"""App icon + crisp vector menu icons (SVG rendered at any DPI)."""
from __future__ import annotations

import os
import sys

from PySide6.QtCore import QByteArray, QRectF, QSize, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

# 24x24 stroke icons, `{c}` is replaced by the colour
_SVG = {
    'download': '<path d="M12 4v11m-5-5l5 5 5-5M5 20h14"/>',
    'queue': '<path d="M4 6h16M4 12h16M4 18h10"/>',
    'lists': '<path d="M4 6h16M4 12h8M4 18h6M17 12.5v8M13 16.5h8"/>',
    'convert': '<path d="M9 4v5H4M15 4v5h5M9 20v-5H4M15 20v-5h5"/>',          # from four sides inwards: it gets smaller
    'history': '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
    'settings': '<circle cx="12" cy="12" r="3"/><path d="M12 2.5v3M12 18.5v3M2.5 12h3M18.5 12h3'
                'M5.3 5.3l2.1 2.1M16.6 16.6l2.1 2.1M5.3 18.7l2.1-2.1M16.6 7.4l2.1-2.1"/>',
}


def asset_path(name: str) -> str:
    base = getattr(sys, '_MEIPASS', None)
    if base:
        return os.path.join(base, 'blokimusic', 'assets', name)
    return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'assets', name)


# every size packaging/brand_assets.py draws: below 160 px the logo's mosaic cells are plain pixels,
# so Qt should pick an exact size instead of shrinking a big one (that blurs the cells)
ICON_FILES = ('icon-16.png', 'icon-20.png', 'icon-24.png', 'icon-32.png', 'icon-40.png', 'icon-48.png',
              'icon-64.png', 'icon-128.png', 'icon.png', 'icon-1024.png')


def app_icon() -> QIcon:
    icon = QIcon()
    for name in ICON_FILES:
        p = asset_path(name)
        if os.path.exists(p):
            icon.addFile(p)
    return icon


def images_ok() -> bool:
    """For the build check: the icon, the arrows of the lists and number fields and the ticks are there and can be drawn."""
    small = (QIcon(asset_path(f'{n}.svg')).pixmap(12, 12) for n in ('chevron-up', 'chevron-down', 'check-dark', 'check-white'))
    return not app_icon().isNull() and not any(p.isNull() for p in small)


def svg_pixmap(key: str, color: str, size: int = 20, dpr: float = 2.0) -> QPixmap:
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
           f'stroke-width="2" stroke-linecap="round" stroke-linejoin="round">{_SVG[key]}</svg>')
    px = int(size * dpr)
    pm = QPixmap(px, px)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    QSvgRenderer(QByteArray(svg.encode())).render(p, QRectF(0, 0, px, px))
    p.end()
    pm.setDevicePixelRatio(dpr)
    return pm


def nav_icon(key: str, normal: str, active: str) -> QIcon:
    icon = QIcon()
    icon.addPixmap(svg_pixmap(key, normal), QIcon.Normal, QIcon.Off)
    icon.addPixmap(svg_pixmap(key, active), QIcon.Normal, QIcon.On)
    icon.addPixmap(svg_pixmap(key, active), QIcon.Active, QIcon.On)
    return icon


ICON_SIZE = QSize(20, 20)
