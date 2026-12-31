"""Sprint 23: the Android trial reuses the core; QuickJS is accepted as a JavaScript runtime (US-81)."""
from blokimusic.core.system import js_runtimes


def test_the_engine_takes_quickjs_too():
    assert js_runtimes('/x/lib/arm64/libqjs.so') == {'quickjs': {'path': '/x/lib/arm64/libqjs.so'}}
    assert js_runtimes('/x/deno') == {'deno': {'path': '/x/deno'}}
    assert js_runtimes('') == js_runtimes(None) == {'deno': {}}
