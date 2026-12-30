"""First-run setup wizard (US-15..US-19): system checks + one-click FFmpeg install."""
from __future__ import annotations

import threading
from typing import Callable

from PySide6.QtCore import QObject, QSize, Qt, QThreadPool, QTimer, Signal
from PySide6.QtWidgets import (QDialog, QFrame, QHBoxLayout, QLabel, QProgressBar, QPushButton, QStackedWidget,
                               QVBoxLayout, QWidget)

from ..core import ffmpeg_setup as fs
from ..core.checks import Check, Level, all_required_ok, run_checks
from ..core.lang import number, tr
from .icons import app_icon
from .workers import Job

_AUTO = object()   # "detect the package for this machine"
BADGE = {Level.OK: ('✓', 'badgeOk'), Level.WARN: ('!', 'badgeWarn'), Level.ERROR: ('✕', 'badgeErr')}


class _InstallSignals(QObject):
    progress = Signal(object)
    finished = Signal(object)
    failed = Signal(str)


def _lbl(text: str, name: str = '', wrap: bool = False) -> QLabel:
    lb = QLabel(text)
    if name:
        lb.setObjectName(name)
    lb.setWordWrap(wrap)
    return lb


def fmt_mb(n: int) -> str:
    return number(n / 1048576)


class SetupDialog(QDialog):
    """installer/checker are injectable so tests can point them at a local server."""
    ffmpeg_installed = Signal(str)

    def __init__(self, output_dir: str, parent=None,
                 installer: Callable[..., fs.InstallResult] = fs.install_ffmpeg,
                 checker: Callable[[str], list[Check]] = run_checks,
                 asset: str | None | object = _AUTO):
        super().__init__(parent)
        self.output_dir = output_dir
        self.installer, self.checker = installer, checker
        self.asset = fs.asset_for() if asset is _AUTO else asset   # None = no official package
        self.checks: list[Check] = []
        self._cancel = threading.Event()
        self._installing = False
        self._jobs: list[Job] = []
        self.setWindowTitle(tr('BlokiMusic – Első beállítás'))
        self.setObjectName('setupDialog')
        self.resize(720, 680)
        self.setMinimumSize(640, 600)

        root = QVBoxLayout(self)
        root.setContentsMargins(36, 32, 36, 28)
        root.setSpacing(18)
        head = QHBoxLayout()
        icon = QLabel()
        icon.setPixmap(app_icon().pixmap(QSize(40, 40)))
        head.addWidget(icon, 0, Qt.AlignTop)
        self.setWindowIcon(app_icon())
        hv = QVBoxLayout()
        hv.setSpacing(4)
        self.h1 = _lbl(tr('Üdv a BlokiMusicban!'), 'h1')
        self.sub = _lbl(tr('Mielőtt elkezded, ellenőrizzük, hogy minden készen áll-e.'), 'muted', True)
        hv.addWidget(self.h1)
        hv.addWidget(self.sub)
        head.addLayout(hv, 1)
        root.addLayout(head)

        steps = QHBoxLayout()
        steps.setSpacing(8)
        self.step_lbls = [_lbl(t, 'step') for t in (tr('1 · Ellenőrzés'), '2 · FFmpeg', tr('3 · Kész'))]
        for s in self.step_lbls:
            steps.addWidget(s, 1)
        root.addLayout(steps)

        self.pages = QStackedWidget()
        self.pages.addWidget(self._checks_page())
        self.pages.addWidget(self._install_page())
        root.addWidget(self.pages, 1)
        self.set_step(0)
        self.refresh()

    # ------------------------------------------------------------ page 1: checks
    def _checks_page(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(16)
        self.list_frame = QFrame()
        self.list_frame.setObjectName('checkList')
        self.list_lay = QVBoxLayout(self.list_frame)
        self.list_lay.setContentsMargins(0, 0, 0, 0)
        self.list_lay.setSpacing(0)
        self.list_lay.addWidget(_lbl(tr('Ellenőrzés folyamatban…'), 'muted'))
        v.addWidget(self.list_frame)
        self.offer = QFrame()
        self.offer.setObjectName('offer')
        ol = QVBoxLayout(self.offer)
        ol.setContentsMargins(18, 14, 18, 14)
        ol.setSpacing(6)
        self.offer_title = _lbl(tr('Letöltsük az FFmpeg-et?'), 'h3')
        self.offer_text = _lbl('', '', True)
        ol.addWidget(self.offer_title)
        ol.addWidget(self.offer_text)
        self.offer.hide()
        v.addWidget(self.offer)
        v.addStretch(1)
        btns = QHBoxLayout()
        self.skip_btn = QPushButton(tr('Kihagyás'))
        self.skip_btn.clicked.connect(self.reject)
        self.recheck_btn = QPushButton(tr('Újraellenőrzés'))
        self.recheck_btn.clicked.connect(self.refresh)
        self.primary = QPushButton(tr('FFmpeg letöltése'))
        self.primary.setObjectName('primary')
        self.primary.clicked.connect(self._primary_clicked)
        btns.addWidget(self.skip_btn)
        btns.addWidget(self.recheck_btn)
        btns.addStretch(1)
        btns.addWidget(self.primary)
        v.addLayout(btns)
        return w

    def refresh(self) -> None:
        self.recheck_btn.setEnabled(False)
        self.primary.setEnabled(False)
        job = Job(lambda: self.checker(self.output_dir))
        job.signals.done.connect(self.show_checks)
        job.signals.failed.connect(lambda _msg, _detail: self.show_checks([]))
        self._jobs.append(job)
        QThreadPool.globalInstance().start(job)

    def show_checks(self, checks: list[Check]) -> None:
        self.checks = checks
        while self.list_lay.count():
            item = self.list_lay.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for i, c in enumerate(checks):
            row = QFrame()
            row.setObjectName('checkRow' if i < len(checks) - 1 else 'checkRowLast')
            h = QHBoxLayout(row)
            h.setContentsMargins(16, 12, 16, 12)
            h.setSpacing(12)
            sym, name = BADGE[c.level]
            badge = _lbl(sym, name)
            badge.setFixedSize(24, 24)
            badge.setAlignment(Qt.AlignCenter)
            h.addWidget(badge)
            col = QVBoxLayout()
            col.setSpacing(2)
            col.addWidget(_lbl(c.title, 'h3'))
            d = _lbl(c.detail, 'errorText' if c.level is Level.ERROR else 'muted', True)
            d.setProperty('check', c.key)
            col.addWidget(d)
            h.addLayout(col, 1)
            row.setAccessibleName(f'{c.title}: {c.detail}')
            self.list_lay.addWidget(row)
        self.recheck_btn.setEnabled(True)
        self._update_offer()
        QTimer.singleShot(0, self, self._make_room)          # the new rows have no size yet

    def _make_room(self) -> None:
        """A long folder takes two lines, and the window has to be taller for them."""
        self.resize(self.width(), max(self.height(), self.layout().totalHeightForWidth(self.width())))

    def ffmpeg_missing(self) -> bool:
        return any(c.key in ('ffmpeg', 'ffprobe') and c.level is not Level.OK for c in self.checks)

    def _update_offer(self) -> None:
        missing = self.ffmpeg_missing()
        if missing and self.asset:
            self.offer_title.setText(tr('Letöltsük az FFmpeg-et?'))
            self.offer_text.setText(tr('A yt-dlp hivatalos buildje ({asset}). SHA-256-tal ellenőrizzük, és a '
                                       'saját felhasználói mappádba telepítjük – rendszergazdai jog nem kell.', asset=self.asset))
            self.primary.setText(tr('FFmpeg letöltése'))
            self.primary.setEnabled(True)
            self.set_step(0)
        elif missing:
            self.offer_title.setText(tr('FFmpeg kézi telepítése szükséges'))
            self.offer_text.setText(tr('Ehhez a rendszerhez nincs hivatalos csomag. Telepítsd ezzel a paranccsal, '
                                       'majd kattints az Újraellenőrzésre:') + f'  {fs.manual_hint()}')
            self.primary.setText(tr('Kész – indulhat'))
            self.primary.setEnabled(False)
        else:
            ok = all_required_ok(self.checks)
            self.offer_title.setText(tr('Minden rendben!') if ok else tr('Még van teendő'))
            self.offer_text.setText(tr('A BlokiMusic használatra kész.') if ok else
                                    tr('Nézd meg a pirossal jelölt sorokat (pl. válassz írható letöltési mappát).'))
            self.primary.setText(tr('Kész – indulhat'))
            self.primary.setEnabled(ok)
            if ok:
                self.set_step(2)
        self.offer.setVisible(bool(self.checks))

    def _primary_clicked(self) -> None:
        if self.ffmpeg_missing() and self.asset:
            self.start_install()
        else:
            self.accept()

    # ------------------------------------------------------------ page 2: install
    def _install_page(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(16)
        card = QFrame()
        card.setObjectName('card')
        cl = QVBoxLayout(card)
        cl.setContentsMargins(20, 18, 20, 18)
        cl.setSpacing(10)
        top = QHBoxLayout()
        self.asset_lbl = _lbl(self.asset or '', 'h3')
        self.pct_lbl = _lbl('0%', 'muted')
        top.addWidget(self.asset_lbl, 1)
        top.addWidget(self.pct_lbl)
        cl.addLayout(top)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        cl.addWidget(self.bar)
        self.size_lbl = _lbl(tr('Kapcsolódás…'), 'muted')
        cl.addWidget(self.size_lbl)
        v.addWidget(card)
        self.step_rows: dict[fs.Step, QLabel] = {}
        for st in (fs.Step.DOWNLOAD, fs.Step.VERIFY, fs.Step.EXTRACT, fs.Step.TEST):
            lb = _lbl('', 'stepRow')
            self.step_rows[st] = lb
            v.addWidget(lb)
        self._mark_steps(None)
        self.err_lbl = _lbl('', 'errorBox', True)
        self.err_lbl.hide()
        v.addWidget(self.err_lbl)
        v.addStretch(1)
        b = QHBoxLayout()
        self.cancel_btn = QPushButton(tr('Mégse'))
        self.cancel_btn.setObjectName('danger')
        self.cancel_btn.clicked.connect(self._cancel_or_back)
        self.done_btn = QPushButton(tr('Kész – indulhat'))
        self.done_btn.setObjectName('primary')
        self.done_btn.setEnabled(False)
        self.done_btn.clicked.connect(self.accept)
        b.addWidget(self.cancel_btn)
        b.addStretch(1)
        b.addWidget(self.done_btn)
        v.addLayout(b)
        return w

    def _mark_steps(self, current: fs.Step | None, done: bool = False) -> None:
        order = [fs.Step.DOWNLOAD, fs.Step.VERIFY, fs.Step.EXTRACT, fs.Step.TEST]
        cur = order.index(current) if current in order else (len(order) if done else -1)
        for i, st in enumerate(order):
            sym = '✓' if i < cur else ('◉' if i == cur else '○')
            self.step_rows[st].setText(f'{sym}   {tr(st.value)}')
            self.step_rows[st].setProperty('state', 'done' if i < cur else 'now' if i == cur else '')
            self.step_rows[st].style().unpolish(self.step_rows[st])
            self.step_rows[st].style().polish(self.step_rows[st])

    def start_install(self) -> None:
        self.pages.setCurrentIndex(1)
        self.set_step(1)
        self.h1.setText(tr('FFmpeg telepítése'))
        self.sub.setText(tr('Ez néhány percig tarthat. Közben nyugodtan várj, a program magától halad.'))
        self.err_lbl.hide()
        self.cancel_btn.setText(tr('Mégse'))
        self.done_btn.setEnabled(False)
        self.bar.setValue(0)
        self._cancel = threading.Event()
        self._installing = True
        sig = _InstallSignals()
        sig.progress.connect(self._on_progress)
        sig.finished.connect(self._on_finished)
        sig.failed.connect(self._on_failed)
        self._sig = sig
        cancel = self._cancel

        def work():
            try:
                res = self.installer(on_progress=sig.progress.emit, cancel=cancel)
            except fs.SetupError as e:
                sig.failed.emit(str(e))
            except Exception as e:  # pragma: no cover - defensive
                sig.failed.emit(tr('Váratlan hiba: {reason}', reason=e))
            else:
                sig.finished.emit(res)
        threading.Thread(target=work, daemon=True, name='ffmpeg-setup').start()

    def _on_progress(self, p: fs.SetupProgress) -> None:
        self._mark_steps(p.step, p.step is fs.Step.DONE)
        if p.step is fs.Step.DOWNLOAD and p.total:
            self.bar.setValue(int(p.percent * 10))
            self.pct_lbl.setText(f'{p.percent:.0f}%')
            speed = f' · {fmt_mb(int(p.speed))} MB/s' if p.speed else ''
            eta = ''
            if p.speed and p.total > p.done:
                eta = ' · ' + tr('kb. {seconds} mp van hátra', seconds=int((p.total - p.done) / p.speed))
            self.size_lbl.setText(f'{fmt_mb(p.done)} / {fmt_mb(p.total)} MB{speed}{eta}')
        elif p.step is not fs.Step.DOWNLOAD:
            self.bar.setValue(1000)
            self.pct_lbl.setText('100%')
            self.size_lbl.setText(tr(p.step.value) + '…' if p.step is not fs.Step.DONE else tr('Telepítve.'))

    def _on_finished(self, res: fs.InstallResult) -> None:
        self._installing = False
        self._mark_steps(None, done=True)
        self.size_lbl.setText(tr('Telepítve: {version}', version=res.version))
        self.cancel_btn.setEnabled(True)          # „Mégse” may have come when everything was in place already
        self.cancel_btn.setText(tr('Vissza az ellenőrzéshez'))
        self.ffmpeg_installed.emit(res.bin_dir)
        self.set_step(2)
        self.done_btn.setEnabled(True)
        self.refresh()   # re-run the checks so page 1 turns green too

    def _on_failed(self, msg: str) -> None:
        self._installing = False
        self.err_lbl.setText(msg + '\n' + tr('Kézi telepítés: {command}', command=fs.manual_hint()))
        self.err_lbl.show()
        self.cancel_btn.setEnabled(True)
        self.cancel_btn.setText(tr('Vissza az ellenőrzéshez'))
        self.size_lbl.setText(tr('A telepítés nem sikerült – a gépen nem maradt félkész fájl.'))

    def _cancel_or_back(self) -> None:
        if self._installing:
            self._cancel.set()
            self.cancel_btn.setEnabled(False)
            self.cancel_btn.setText(tr('Megszakítás…'))
            return
        self.cancel_btn.setEnabled(True)
        self.pages.setCurrentIndex(0)
        self.h1.setText(tr('Üdv a BlokiMusicban!'))
        self.sub.setText(tr('Mielőtt elkezded, ellenőrizzük, hogy minden készen áll-e.'))
        self.refresh()

    # ------------------------------------------------------------ misc
    def set_step(self, idx: int) -> None:
        for i, s in enumerate(self.step_lbls):
            state = 'done' if i < idx else 'now' if i == idx else ''
            base = s.text().rstrip(' ✓')
            s.setText(base + (' ✓' if state == 'done' else ''))
            s.setProperty('state', state)
            s.style().unpolish(s)
            s.style().polish(s)

    def reject(self) -> None:
        if self._installing:
            self._cancel.set()
        super().reject()
