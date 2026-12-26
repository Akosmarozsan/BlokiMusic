"""„Mégse” while FFmpeg is being installed: it counts after the download too, until the new files are put in place."""
import os
import threading

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
pytest.importorskip('PySide6')

from blokimusic.core import ffmpeg_setup as fs  # noqa: E402
from test_sprint4_gui import wait_until  # noqa: E402
from test_sprint5_gui import app, make_dialog, pkg  # noqa: E402,F401
from test_sprint5_setup import _good_files, _install  # noqa: E402


@pytest.mark.parametrize('step', [fs.Step.VERIFY, fs.Step.EXTRACT, fs.Step.TEST])
def test_cancel_after_the_download_installs_nothing(pkg, tmp_path, step):  # noqa: F811
    pkg.publish(_good_files())
    cancel = threading.Event()

    def on_progress(p):
        if p.step is step:
            cancel.set()
    with pytest.raises(fs.SetupError, match='megszakítottad'):
        _install(pkg, tmp_path / 'root', on_progress=on_progress, cancel=cancel)
    assert os.listdir(tmp_path / 'root') == []


def test_cancel_that_comes_too_late_leaves_a_usable_wizard(app, pkg, tmp_path):  # noqa: F811
    pkg.publish(_good_files())
    dlg, _ = make_dialog(pkg, tmp_path)
    assert wait_until(lambda: dlg.checks, 30)
    install = dlg.installer

    def ends_just_before_the_click(on_progress, cancel):
        res = install(on_progress=on_progress)
        assert cancel.wait(30)
        return res
    dlg.installer = ends_just_before_the_click
    dlg.primary.click()
    dlg.cancel_btn.click()
    assert wait_until(dlg.done_btn.isEnabled, 60)
    assert dlg.cancel_btn.text() == 'Vissza az ellenőrzéshez' and dlg.cancel_btn.isEnabled()
    dlg.cancel_btn.click()
    assert dlg.pages.currentIndex() == 0
    dlg.reject()
