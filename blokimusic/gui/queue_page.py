"""The "Sor" page: every download in one row, with pause, order and cancel (US-51, 53, 54)."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QPoint, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QPainter
from PySide6.QtWidgets import (QAbstractButton, QAbstractItemView, QFrame, QHBoxLayout, QHeaderView, QMenu,
                               QProgressBar, QPushButton, QSizePolicy, QTableWidget, QVBoxLayout, QWidget)

from ..core.job import PREVIEW
from ..core.models import DownloadRequest, Mode, Status
from ..core.quality import audio_text
from ..core.queue import Task
from .error_dialog import ErrorDialog
from .widgets import CELL, Elided, label, open_folder, restyle

ROW_HEIGHT = 64
ITEMS, FORMAT, PROGRESS, ACTIONS = 1, 2, 3, 4                   # columns; the titles get what is left
WIDTHS = {ITEMS: 128, FORMAT: 142, PROGRESS: 200, ACTIONS: 222}
TIGHT = WIDTHS | {ITEMS: 126, PROGRESS: 138}                    # a playlist in a narrow window
NARROW = 800              # px: below this the format column gives its place to the titles
MOVABLE = (Status.QUEUED, Status.PAUSED)


def describe_format(req: DownloadRequest) -> str:
    if req.mode is Mode.AUDIO:
        return audio_text(req)[0]
    q = f'{req.max_height}p' if req.max_height else 'Legjobb'
    subs = ' · felirat' if req.embed_subtitles or req.subtitle_file else ''
    return f'{req.video_format.upper()} · {q}{subs}'


def format_texts(task: Task) -> tuple[str, str]:
    """The format column: what the file really is, and the bitrate of a weaker source (US-48)."""
    if task.request.mode is Mode.AUDIO:
        return audio_text(task.request, task.source, task.kbps)
    return describe_format(task.request), ''


def fmt_speed(b: float | None) -> str:
    return f'{b / 1048576:.1f} MB/s'.replace('.', ',') if b else ''


def fmt_eta(s: int | None) -> str:
    if s is None:
        return ''
    h, rem = divmod(int(s), 3600)
    m, sec = divmod(rem, 60)
    return f'{h}:{m:02d}:{sec:02d}' if h else f'{m}:{sec:02d}'


def state_text(task: Task, place: int = 0) -> str:
    """First part of a row's second line; `place`: where a waiting download stands among the waiting ones."""
    if task.pausing:
        return 'Szüneteltetés…'
    if task.retry and not task.finished and task.status is not Status.PAUSED:
        return 'Újrapróbálás…'
    if task.copying:
        return 'Másolás a mappába'
    if task.held_back:
        return 'Várakozik, mert az oldal most túlterhelt'
    if task.status is Status.QUEUED and place:
        return f'Várakozik, {place}. a sorban'
    if task.status is Status.DONE and task.incomplete:
        samples = sum(n == PREVIEW for _, n in task.incomplete)
        if not task.request.playlist:
            return 'Kész, de csak előzetes' if samples else 'Kész, de hiányos'
        return 'Kész, ' + ', '.join(f'{n} {what}' for n, what in (
            (len(task.incomplete) - samples, 'hiányos'), (samples, 'csak előzetes'), (len(task.skipped), 'kimaradt')) if n)
    if task.status is Status.DONE and task.skipped:
        return f'Kész, {len(task.skipped)} elem kimaradt'
    return task.status.value


class Handle(QAbstractButton):
    """The six dots at the start of a waiting row: drag it, or use the arrow keys, to change the order."""
    dragged = Signal(QPoint)      # global position while the mouse button is down
    dropped = Signal()
    stepped = Signal(int)         # -1: up, 1: down

    def __init__(self):
        super().__init__()
        self.setFixedSize(20, 36)
        self.setCursor(Qt.OpenHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.setToolTip('Fogd meg és húzd a helyére. Billentyűzettel: fel és le nyíl.')
        self.setAccessibleName('Sorrend módosítása')
        self._dragging = False

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        strong = self.underMouse() or self.hasFocus() or self._dragging
        colour = self.palette().windowText().color()
        colour.setAlphaF(0.95 if strong else 0.45)
        p.setBrush(colour)
        for x in (6, 12):
            for y in (10, 16, 22):
                p.drawEllipse(QRectF(x, y, 3.2, 3.2))
        if self.hasFocus():
            p.setBrush(Qt.NoBrush)
            p.setPen(colour)
            p.drawRoundedRect(QRectF(0.5, 0.5, self.width() - 1, self.height() - 1), 5, 5)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self._dragging = True
            self.setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self, event) -> None:
        if self._dragging:
            self.dragged.emit(event.globalPosition().toPoint())

    def mouseReleaseEvent(self, event) -> None:
        if self._dragging:
            self._dragging = False
            self.setCursor(Qt.OpenHandCursor)
            self.update()
            self.dropped.emit()

    def keyPressEvent(self, event) -> None:
        step = {Qt.Key_Up: -1, Qt.Key_Down: 1}.get(event.key())
        if step:
            self.stepped.emit(step)
        else:
            super().keyPressEvent(event)


def items_text(task: Task) -> tuple[str, str]:
    """The "Elemek" column of a playlist: how many of its items are ready, and how many are downloading right now."""
    if not task.request.playlist or not task.playlist_count:
        return '', ''
    left_out = len(task.skipped) or task.playlist_failed
    ready = task.playlist_done - left_out
    if not task.playlist_done and not task.playlist_active:
        first = f'{task.playlist_count} elem'
    else:
        first = f'{ready} / {task.playlist_count} kész'
    if task.playlist_active:
        return first, f'{task.playlist_active} töltődik most'
    return first, f'{left_out} kimaradt' if left_out else ''


def two_lines(first: QWidget, second: QWidget) -> QWidget:
    """A cell with one or two lines, in the middle of its height."""
    cell = QWidget()
    lay = QVBoxLayout(cell)
    lay.setContentsMargins(8, 8, 4, 8)
    lay.setSpacing(2)
    lay.addStretch(1)
    lay.addWidget(first)
    lay.addWidget(second)
    lay.addStretch(1)
    return cell


class Row:
    """The widgets of one row."""

    def __init__(self, table: QTableWidget, row: int):
        self.handle = Handle()
        first = QWidget()
        fl = QHBoxLayout(first)
        fl.setContentsMargins(6, 4, 6, 4)
        fl.setSpacing(6)
        self.dots = QWidget()                      # keeps the titles in line when there is no handle
        self.dots.setFixedWidth(20)
        dl = QHBoxLayout(self.dots)
        dl.setContentsMargins(0, 0, 0, 0)
        dl.addWidget(self.handle)
        fl.addWidget(self.dots)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        self.title, self.sub = Elided('h3'), Elided('muted')
        for lb in (self.title, self.sub):
            lb.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            texts.addWidget(lb)
        fl.addLayout(texts, 1)
        table.setCellWidget(row, 0, first)

        self.items, self.active = label('', 'h3'), label('', 'active')
        self.format, self.source = label(''), label('', 'muted')
        self.cells = {ITEMS: two_lines(self.items, self.active), FORMAT: two_lines(self.format, self.source)}
        for column, cell in self.cells.items():
            table.setCellWidget(row, column, cell)

        progress = QWidget()
        pl = QVBoxLayout(progress)
        pl.setContentsMargins(8, 8, 12, 8)
        pl.setSpacing(2)
        line = QHBoxLayout()
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        self.percent = label('')
        self.percent.setFixedWidth(44)
        self.percent.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        line.addWidget(self.bar, 1)
        line.addWidget(self.percent)
        self.speed = Elided('muted')
        self.speed.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        pl.addStretch(1)
        pl.addLayout(line)
        pl.addWidget(self.speed)
        pl.addStretch(1)
        table.setCellWidget(row, PROGRESS, progress)

        actions = QWidget()
        al = QHBoxLayout(actions)
        al.setContentsMargins(6, 0, 10, 0)
        al.setSpacing(8)
        self.pause, self.main = QPushButton('Szünet'), QPushButton('Mégse')
        self.pause.setObjectName('small')
        self.main.setObjectName('danger')
        self.pause.setFixedWidth(102)
        self.main.setFixedWidth(82)
        al.addStretch(1)
        self.detail = QPushButton('Részletek')     # on a failed row, where the others have Szünet
        self.detail.setObjectName('small')
        self.detail.setFixedWidth(102)
        self.detail.setToolTip('Az eredeti hibaüzenet és a napló')
        al.addWidget(self.pause)
        al.addWidget(self.detail)
        al.addWidget(self.main)
        table.setCellWidget(row, ACTIONS, actions)

    def show_task(self, task: Task, place: int) -> None:
        self.title.setText(task.title)
        form, source = format_texts(task)
        self.title.setToolTip(f'{task.title}\n{form}' + (f' ({source})' if source else ''))
        self.format.setText(form)
        self.source.setText(source)
        self.source.setVisible(bool(source))
        items, second = items_text(task)
        self.items.setText(items)
        self.active.setText(second)
        self.active.setVisible(bool(second))
        restyle(self.active, 'active' if task.playlist_active else 'muted')
        failed = task.status is Status.ERROR
        # the reason of an error matters more than the URL; else the status first, so it always shows
        self.sub.setText(f'Hiba: {task.error}' if failed
                         else f'{state_text(task, place)} · {task.request.url[:60]}')
        left_out = '\n'.join(f'{title}: {why}' for title, why in task.skipped[:15])
        holes = '\n'.join(f'{title}: {n} darab hiányzik' for title, n in task.incomplete[:15] if n != PREVIEW)
        samples = '\n'.join(title for title, n in task.incomplete[:15] if n == PREVIEW)
        self.sub.setToolTip(task.error or '\n\n'.join(filter(None, (
            f'Hiányos, mert az oldal nem adta ki minden darabját:\n{holes}' if holes else '',
            f'Csak előzetes, mert az oldal a teljes dalt nem adja ki:\n{samples}' if samples else '',
            f'Kimaradt:\n{left_out}' if left_out else ''))))
        restyle(self.sub, 'errorText' if failed else 'warnText' if task.incomplete else 'muted')
        self.bar.setValue(int(task.percent * 10))
        restyle(self.bar, state={Status.DONE: 'proc' if task.incomplete else 'done', Status.PROCESSING: 'proc', Status.ERROR: 'err',
                                 Status.PAUSED: 'paused', Status.CANCELLED: 'paused'}.get(task.status, ''))
        self.percent.setText(f'{task.percent:.0f}%')
        speed = left = ''
        if task.status is Status.DOWNLOADING and not task.pausing:
            speed, left = fmt_speed(task.speed), f'még {fmt_eta(task.eta)}' if task.eta is not None else ''
        self.speed.setText(' · '.join(p for p in (speed, left) if p), left)     # the time matters more than the speed
        self.speed.setVisible(bool(self.speed.text()))
        self.handle.setVisible(task.status in MOVABLE)

        stopped = task.pausing or task.status is Status.PAUSED
        self.pause.setVisible(not task.finished)
        self.detail.setVisible(failed and bool(task.detail))
        self.pause.setText('Folytatás' if stopped else 'Szünet')
        self.pause.setToolTip('Onnan folytatja, ahol abbahagyta' if stopped
                              else 'A letöltés megáll, a félkész fájl megmarad')
        restyle(self.pause, 'primarySmall' if stopped else 'small')
        text, kind, tip = {
            Status.DONE: ('Mappa', 'small', 'A letöltött fájl mappájának megnyitása'),
            Status.ERROR: ('Újra', 'small', 'Újraindítás ugyanazokkal a beállításokkal'),
            Status.CANCELLED: ('Újra', 'small', 'Újraindítás ugyanazokkal a beállításokkal'),
        }.get(task.status, ('Mégse', 'danger', 'A letöltés megszakítása, a félkész fájl törlése'))
        self.main.setText(text)
        self.main.setToolTip(tip)
        restyle(self.main, kind)


class QueuePage(QWidget):
    cancel_requested = Signal(int)
    retry_requested = Signal(int)          # US-43: "Újra" on a failed or cancelled row
    clear_requested = Signal()
    pause_requested = Signal(int)
    resume_requested = Signal(int)
    pause_all_requested = Signal()
    resume_all_requested = Signal()
    move_requested = Signal(int, object)   # task id, id of the task it goes in front of (None: to the end)

    COLS = ['Cím', 'Elemek', 'Formátum', 'Haladás', 'Művelet']

    def __init__(self):
        super().__init__()
        self.rows: dict[int, int] = {}     # task id -> row number (its place on the screen may differ)
        self.widgets: dict[int, Row] = {}
        self.tasks: dict[int, Task] = {}
        self._known: dict[int, Status] = {}
        self._target: tuple[int | None] | None = None      # where a dragged row would land
        self._new: int | None = None                       # the task to scroll to (US-50)
        root = QVBoxLayout(self)
        root.setContentsMargins(40, 32, 40, 32)
        root.setSpacing(20)
        head = QHBoxLayout()
        head.setSpacing(12)
        col = QVBoxLayout()
        col.addWidget(label('Letöltési sor', 'h1'))
        self.summary = Elided('muted')
        self.summary.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.summary.setText('A sor üres.')
        col.addWidget(self.summary)
        head.addLayout(col, 1)
        self.all_btn = QPushButton('Összes szüneteltetése')
        self.all_btn.clicked.connect(self._pause_or_resume_all)
        self.all_btn.hide()
        self.clear_btn = QPushButton('Befejezettek törlése')
        self.clear_btn.clicked.connect(self.clear_requested)
        head.addWidget(self.all_btn, 0, Qt.AlignBottom)
        head.addWidget(self.clear_btn, 0, Qt.AlignBottom)
        root.addLayout(head)
        self.table = t = QTableWidget(0, len(self.COLS))
        t.setObjectName('queue')
        t.setHorizontalHeaderLabels(self.COLS)
        t.verticalHeader().hide()
        t.setShowGrid(False)
        t.setEditTriggers(QAbstractItemView.NoEditTriggers)
        t.setSelectionMode(QAbstractItemView.NoSelection)
        t.setFocusPolicy(Qt.NoFocus)
        t.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        t.setContextMenuPolicy(Qt.CustomContextMenu)
        t.customContextMenuRequested.connect(self._menu)
        hh = t.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.Stretch)
        for i, w in WIDTHS.items():
            hh.setSectionResizeMode(i, QHeaderView.Fixed)
            t.setColumnWidth(i, w)
        t.setColumnHidden(ITEMS, True)       # only when there is a playlist in the queue
        hh.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        root.addWidget(t, 1)
        self.drop_line = QFrame(t.viewport())
        self.drop_line.setObjectName('dropLine')
        self.drop_line.hide()

    # ---- rows
    def update_task(self, task: Task) -> None:
        self.tasks[task.id] = task
        if task.id not in self.rows:
            row = self.table.rowCount()
            self.table.insertRow(row)
            self.table.setRowHeight(row, ROW_HEIGHT)
            self.rows[task.id] = row
            self.widgets[task.id] = w = Row(self.table, row)
            tid = task.id
            w.main.clicked.connect(lambda _=False: self._action(tid))
            w.pause.clicked.connect(lambda _=False: self._pause_or_resume(tid))
            w.detail.clicked.connect(lambda _=False: self._show_details(tid))
            w.handle.dragged.connect(lambda pos: self._drag(tid, pos))
            w.handle.dropped.connect(lambda: self._drop(tid))
            w.handle.stepped.connect(lambda step: self._step(tid, step))
            self._new = tid
            QTimer.singleShot(0, self, self._scroll_to_new)
        if self._known.get(task.id) is not task.status:
            self._known[task.id] = task.status
            self._show_all()                 # somebody else's place in the line may have changed too
        else:
            self._show(task)
        self._columns()
        self._summary()

    def _scroll_to_new(self) -> None:
        """When the page is hidden, or not laid out yet, it waits until the page is on the screen."""
        if self._new in self.rows and self.isVisible():
            self.table.scrollTo(self.table.model().index(self.rows[self._new], 0))
            self._new = None

    def showEvent(self, event) -> None:
        super().showEvent(event)
        QTimer.singleShot(0, self, self._scroll_to_new)

    def _show(self, task: Task, place: int | None = None) -> None:
        if place is None:
            waiting = [i for i in self.order() if self.tasks[i].status is Status.QUEUED]
            place = waiting.index(task.id) + 1 if task.id in waiting else 0
        self.widgets[task.id].show_task(task, place)

    def _show_all(self) -> None:
        place = 0
        for tid in self.order():
            waiting = self.tasks[tid].status is Status.QUEUED
            place += waiting
            self._show(self.tasks[tid], place if waiting else 0)

    def order(self) -> list[int]:
        """Task ids from top to bottom."""
        vh = self.table.verticalHeader()
        return sorted(self.rows, key=lambda tid: vh.visualIndex(self.rows[tid]))

    def main_button(self, tid: int) -> QPushButton:
        return self.widgets[tid].main

    def _action(self, tid: int) -> None:
        task = self.tasks.get(tid)
        if not task:
            return
        if task.status is Status.DONE:
            open_folder(task.files[0] if task.files else task.request.output_dir)
        elif task.status in (Status.ERROR, Status.CANCELLED):
            self.retry_requested.emit(tid)
        else:
            self.cancel_requested.emit(tid)

    def _show_details(self, tid: int) -> None:
        task = self.tasks.get(tid)
        if task:
            ErrorDialog(task.error, task.detail, task.title, self).exec()

    # ---- pause
    def _pause_or_resume(self, tid: int) -> None:
        task = self.tasks.get(tid)
        if task and not task.finished:
            stopped = task.pausing or task.status is Status.PAUSED
            (self.resume_requested if stopped else self.pause_requested).emit(tid)

    def _pausable(self) -> bool:
        return any(not t.finished and not t.pausing and t.status is not Status.PAUSED for t in self.tasks.values())

    def _pause_or_resume_all(self) -> None:
        (self.pause_all_requested if self._pausable() else self.resume_all_requested).emit()

    # ---- order
    def place(self, tid: int, before: int | None) -> None:
        """Shows a row in front of another one (None: at the end); the queue itself is moved elsewhere."""
        vh = self.table.verticalHeader()
        old = vh.visualIndex(self.rows[tid])
        new = vh.visualIndex(self.rows[before]) if before is not None else self.table.rowCount()
        vh.moveSection(old, new - 1 if new > old else new)
        self._show_all()

    def _neighbours(self, tid: int) -> tuple[list[int], int]:
        """The rows that can change places, and where this one is among them."""
        ids = [i for i in self.order() if self.tasks[i].status in MOVABLE]
        return ids, ids.index(tid) if tid in ids else -1

    def _step(self, tid: int, step: int) -> None:
        ids, at = self._neighbours(tid)
        if at < 0 or not 0 <= at + step < len(ids):
            return
        if step < 0:
            self.move_requested.emit(tid, ids[at - 1])
        else:
            self.move_requested.emit(tid, ids[at + 2] if at + 2 < len(ids) else None)
        self.widgets[tid].handle.setFocus()

    def _drag(self, tid: int, pos: QPoint) -> None:
        view = self.table.viewport()
        y = view.mapFromGlobal(pos).y()
        bar = self.table.verticalScrollBar()
        if y < 20 or y > view.height() - 20:                       # near the edge: scroll along
            bar.setValue(bar.value() + (-12 if y < 20 else 12))
        order = self.order()
        before, line = None, 0
        for i in order:
            top, height = self.table.rowViewportPosition(self.rows[i]), self.table.rowHeight(self.rows[i])
            if y < top + height / 2:
                before, line = i, top
                break
            line = top + height
        self._target = (before,)
        self.drop_line.setGeometry(0, max(0, line - 1), view.width(), 3)
        self.drop_line.show()
        self.drop_line.raise_()

    def _drop(self, tid: int) -> None:
        target, self._target = self._target, None
        self.drop_line.hide()
        if target is None or target[0] == tid:
            return
        order = self.order()
        at = order.index(tid)
        if (order[at + 1] if at + 1 < len(order) else None) != target[0]:
            self.move_requested.emit(tid, target[0])

    def row_menu(self, tid: int) -> QMenu | None:
        ids, at = self._neighbours(tid)
        if at < 0:
            return None
        menu = QMenu(self)
        last = len(ids) - 1
        for text, on, target in (('Legelsőnek', at > 0, lambda: self.move_requested.emit(tid, ids[0])),
                                 ('Feljebb', at > 0, lambda: self._step(tid, -1)),
                                 ('Lejjebb', at < last, lambda: self._step(tid, 1)),
                                 ('Legutolsónak', at < last, lambda: self.move_requested.emit(tid, None))):
            a = QAction(text, menu)
            a.setEnabled(on)
            a.triggered.connect(lambda _=False, go=target: go())
            menu.addAction(a)
        return menu

    def _menu(self, pos: QPoint) -> None:
        row = self.table.rowAt(pos.y())
        tid = next((i for i, r in self.rows.items() if r == row), None)
        menu = self.row_menu(tid) if tid is not None else None
        if menu:
            menu.exec(self.table.viewport().mapToGlobal(pos))

    # ---- head
    def _summary(self) -> None:
        ts = list(self.tasks.values())
        count = {s: sum(1 for t in ts if t.status is s) for s in Status}
        running = [t for t in ts if t.running]
        speed = fmt_speed(sum(t.speed or 0 for t in running if t.status is Status.DOWNLOADING))
        items = sum(t.playlist_active or 1 for t in running)
        parts = [f'{len(running)} fut' if running else '',
                 f'{items} elem egyszerre' if items > len(running) else '',
                 f'{count[Status.QUEUED]} várakozik' if count[Status.QUEUED] else '',
                 f'{count[Status.PAUSED]} szünetel' if count[Status.PAUSED] else '',
                 f'{count[Status.DONE]} kész' if count[Status.DONE] else '',
                 f'{count[Status.ERROR]} hibás' if count[Status.ERROR] else '',
                 f'összesen {speed}' if speed else '']
        text = ' · '.join(p for p in parts if p)
        self.summary.setText(text or ('Minden letöltés leállt.' if ts else 'A sor üres.'))
        pausable = self._pausable()
        self.all_btn.setVisible(pausable or count[Status.PAUSED] > 0 or any(t.pausing for t in running))
        self.all_btn.setText('Összes szüneteltetése' if pausable else 'Összes folytatása')

    def active_count(self) -> int:
        return sum(1 for t in self.tasks.values() if not t.finished)

    def rebuild(self, tasks: list[Task]) -> None:
        bar = self.table.verticalScrollBar()
        at = bar.value()
        self.table.setRowCount(0)
        for d in (self.rows, self.widgets, self.tasks, self._known):
            d.clear()
        self._columns()
        for t in tasks:
            self.update_task(t)
        self._new = None                     # none of them is new: the list stays where it was
        self.table.doItemsLayout()
        bar.setValue(at)
        self._summary()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._columns()

    def _columns(self) -> None:
        lists = any(items_text(t)[0] for t in self.tasks.values())
        narrow = self.table.width() < NARROW
        self.table.setColumnHidden(ITEMS, not lists)
        self.table.setColumnHidden(FORMAT, narrow)
        widths = dict(TIGHT if lists and narrow else WIDTHS)
        # these are never cut off, also when Windows shows larger or other letters
        for i in (ITEMS, FORMAT):
            widths[i] = max([widths[i], *(r.cells[i].sizeHint().width() + CELL for r in self.widgets.values())])
        for i, w in widths.items():
            if self.table.columnWidth(i) != w:
                self.table.setColumnWidth(i, w)

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.PaletteChange:
            for w in self.widgets.values():
                w.handle.update()
