"""The small bars: 'a new BlokiMusic is out' (US-29), 'there is a link on the clipboard' (US-30),
'some downloads were left unfinished' (US-35) and 'the history was cleared' (US-49)."""
from __future__ import annotations

from html import escape

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QWidget

from ..core.lang import tr
from ..core.links import all_links, short_link
from ..core.updates import Release


def _pixmap(kind: str, color: str, size: int = 20, ratio: float = 2.0) -> QPixmap:
    """A small line icon drawn in code: 'update' (arrow up in a circle), 'resume' (a play mark in a circle)
    or 'link' (two chain links)."""
    pm = QPixmap(int(size * ratio), int(size * ratio))
    pm.setDevicePixelRatio(ratio)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    pen = QPen(color)
    pen.setWidthF(1.8)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    p.setPen(pen)
    s = size / 20
    if kind == 'update':
        p.drawEllipse(QRectF(2 * s, 2 * s, 16 * s, 16 * s))
        p.drawLine(QPointF(10 * s, 14 * s), QPointF(10 * s, 6 * s))
        path = QPainterPath(QPointF(6.5 * s, 9.5 * s))
        path.lineTo(10 * s, 6 * s)
        path.lineTo(13.5 * s, 9.5 * s)
        p.drawPath(path)
    elif kind == 'resume':
        p.drawEllipse(QRectF(2 * s, 2 * s, 16 * s, 16 * s))
        path = QPainterPath(QPointF(8.2 * s, 6.6 * s))
        path.lineTo(13.4 * s, 10 * s)
        path.lineTo(8.2 * s, 13.4 * s)
        path.closeSubpath()
        p.setBrush(QColor(color))
        p.drawPath(path)
    else:
        p.translate(10 * s, 10 * s)
        p.rotate(-45)
        p.drawRoundedRect(QRectF(-8.5 * s, -3 * s, 9 * s, 6 * s), 3 * s, 3 * s)
        p.drawRoundedRect(QRectF(-0.5 * s, -3 * s, 9 * s, 6 * s), 3 * s, 3 * s)
    p.end()
    return pm


class UpdateBar(QWidget):
    """'Megjelent a BlokiMusic X.Y.Z.' with Letöltés (opens the installer in the browser) and Később."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.release: Release | None = None
        lay = QHBoxLayout(self)
        lay.setContentsMargins(40, 20, 40, 0)
        frame = QFrame()
        frame.setObjectName('updateBar')
        fl = QHBoxLayout(frame)
        fl.setContentsMargins(16, 10, 12, 10)
        fl.setSpacing(12)
        self.icon = QLabel()
        self.icon.setFixedSize(QSize(20, 20))
        fl.addWidget(self.icon)
        self.text = QLabel()
        self.text.setObjectName('updateText')
        self.text.setWordWrap(True)
        self.text.setTextFormat(Qt.RichText)
        fl.addWidget(self.text, 1)
        self.download_btn = QPushButton(tr('Letöltés'))
        self.download_btn.setObjectName('primarySmall')
        self.download_btn.setCursor(Qt.PointingHandCursor)
        self.download_btn.clicked.connect(self.download)
        fl.addWidget(self.download_btn)
        self.later_btn = QPushButton(tr('Később'))
        self.later_btn.setObjectName('small')
        self.later_btn.setToolTip(tr('Elrejti most; a következő indításkor újra szól, amíg nem frissítesz.'))
        self.later_btn.clicked.connect(self.hide)
        fl.addWidget(self.later_btn)
        lay.addWidget(frame)
        self.hide()

    def set_colors(self, accent: str, muted: str) -> None:
        """Theme change: redraw the icon and the text colours, without showing a hidden bar."""
        self._muted = muted
        self.icon.setPixmap(_pixmap('update', accent))
        if self.release is not None and not self.download_btn.isHidden():
            self._render()

    def show_release(self, rel: Release, current: str) -> None:
        self.release, self._current = rel, current
        self._render()
        self.download_btn.show()
        self.later_btn.setText(tr('Később'))
        self.show()

    def _render(self) -> None:
        muted = getattr(self, '_muted', '#97A5B4')
        self.text.setText('<b>' + tr('Megjelent a BlokiMusic {version}.', version=self.release.version) + '</b> '
                          f'<span style="color:{muted}">'
                          + tr('Jelenleg: {version}. A beállításaid és az előzményeid megmaradnak.', version=self._current)
                          + '</span>')

    def download(self) -> None:
        if self.release is None:
            return
        QDesktopServices.openUrl(QUrl(self.release.setup_url))
        self.text.setText(tr('A telepítő letöltése elindult a böngészőben. Ha kész, futtasd, és kövesd a lépéseit; '
                             'a beállításaid megmaradnak.'))
        self.download_btn.hide()
        self.later_btn.setText(tr('Bezárás'))


class ResumeBar(QWidget):
    """'3 letöltés félbemaradt.' with Folytatás and Később, at the first start after they were left there."""
    accepted = Signal()
    dismissed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._titles: list[str] = []
        self._wanted = True             # not on the Sor page: the rows there say the same
        lay = QHBoxLayout(self)
        lay.setContentsMargins(40, 20, 40, 0)
        frame = QFrame()
        frame.setObjectName('updateBar')
        fl = QHBoxLayout(frame)
        fl.setContentsMargins(16, 10, 12, 10)
        fl.setSpacing(12)
        self.icon = QLabel()
        self.icon.setFixedSize(QSize(20, 20))
        fl.addWidget(self.icon)
        self.text = QLabel()
        self.text.setObjectName('updateText')
        self.text.setWordWrap(True)
        self.text.setTextFormat(Qt.RichText)
        fl.addWidget(self.text, 1)
        self.go_btn = QPushButton(tr('Folytatás'))
        self.go_btn.setObjectName('primarySmall')
        self.go_btn.setCursor(Qt.PointingHandCursor)
        self.go_btn.setToolTip(tr('Onnan folytatja, ahol abbahagyta'))
        self.go_btn.clicked.connect(self.accepted)
        fl.addWidget(self.go_btn)
        self.later_btn = QPushButton(tr('Később'))
        self.later_btn.setObjectName('small')
        self.later_btn.setToolTip(tr('Szüneteltetve maradnak a Sor oldalon'))
        self.later_btn.clicked.connect(self.dismissed)
        fl.addWidget(self.later_btn)
        lay.addWidget(frame)
        self.hide()

    def set_colors(self, accent: str, muted: str) -> None:
        self._muted = muted
        self.icon.setPixmap(_pixmap('resume', accent))
        self._render()

    def offer(self, titles: list[str]) -> None:
        self._titles = titles
        self._render()
        self.show_on(self._wanted)

    def show_on(self, page: bool) -> None:
        self._wanted = page
        self.setVisible(page and bool(self._titles))

    def _render(self) -> None:
        names = ', '.join(t if len(t) <= 34 else t[:33].rstrip(' ([{\'"„“”‘’–-|,:') + '…' for t in self._titles[:2])
        more = ' ' + tr('és még {count}', count=len(self._titles) - 2) if len(self._titles) > 2 else ''
        self.text.setText('<b>' + tr('{n} letöltés félbemaradt.', n=len(self._titles)) + '</b> '
                          f'<span style="color:{getattr(self, "_muted", "#97A5B4")}">{escape(names)}{more}</span>')


class UndoBar(QFrame):
    """What has just happened, with a button that takes it back; it stays until it is used or hidden."""
    undone = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName('updateBar')
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 10, 12, 10)
        lay.setSpacing(12)
        self.text = QLabel()
        self.text.setWordWrap(True)
        self.text.setTextFormat(Qt.RichText)
        lay.addWidget(self.text, 1)
        self.undo_btn = QPushButton(tr('Visszavonás'))
        self.undo_btn.setObjectName('primarySmall')
        self.undo_btn.setCursor(Qt.PointingHandCursor)
        self.undo_btn.clicked.connect(self.undone)
        lay.addWidget(self.undo_btn)
        self.hide()

    def offer(self, html: str) -> None:
        self.text.setText(html)
        self.show()


class SpotifyBar(QFrame):
    """What a Spotify link means here. Shown from the moment such a link is in the field, so nobody starts a
    download without knowing it."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName('updateBar')
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 12, 16, 12)
        self.text = QLabel(tr('<b>A hang nem a Spotifyról jön.</b> A program minden dalhoz a teljesen megegyező felvételt '
                              'keresi meg a YouTube-on, a cím, az előadó és a hossz alapján, és azt tölti le. '
                              'Ha nincs ilyen, nem tölt le helyette mást.'))
        self.text.setWordWrap(True)
        self.text.setTextFormat(Qt.RichText)
        lay.addWidget(self.text, 1)
        self.hide()


class ClipboardBar(QFrame):
    """'Link a vágólapon: youtube.com/…' with one button that pastes and analyses it, and a close cross. For several
    links (US-70), with a space between them in `url`: 'A vágólapon: 10 link'."""
    accepted = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.url = ''
        self.setObjectName('clipOffer')
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 6, 8, 6)
        lay.setSpacing(10)
        self.icon = QLabel()
        self.icon.setFixedSize(QSize(20, 20))
        lay.addWidget(self.icon)
        self.text = QLabel()
        self.text.setObjectName('muted')
        self.text.setTextFormat(Qt.RichText)
        lay.addWidget(self.text, 1)
        self.use_btn = QPushButton(tr('Beillesztés és elemzés'))
        self.use_btn.setObjectName('primarySmall')
        self.use_btn.setCursor(Qt.PointingHandCursor)
        self.use_btn.clicked.connect(lambda: self.accepted.emit(self.url))
        lay.addWidget(self.use_btn)
        self.close_btn = QPushButton('×')
        self.close_btn.setObjectName('iconBtn')
        self.close_btn.setToolTip(tr('Nem kérem'))
        self.close_btn.setAccessibleName(tr('Ajánlat bezárása'))
        self.close_btn.clicked.connect(self.hide)
        lay.addWidget(self.close_btn)
        self.hide()

    def set_colors(self, accent: str, text: str) -> None:
        self._text = text
        self.icon.setPixmap(_pixmap('link', accent))
        if self.url:
            self._fill()

    def offer(self, url: str) -> None:
        self.url = url
        self._fill()
        self.show()

    def _fill(self) -> None:
        text = getattr(self, '_text', '#E6ECF2')
        links = all_links(self.url)
        many = len(links) > 1
        shown = tr('{n} link', n=len(links)) if many else escape(short_link(self.url))
        self.text.setText(f'{tr("A vágólapon") if many else tr("Link a vágólapon")}: '
                          f'<span style="color:{text}; font-weight:600">{shown}</span>')
        self.text.setToolTip('\n'.join(links[:20]))
        self.use_btn.setText(tr('Beillesztés') if many else tr('Beillesztés és elemzés'))
