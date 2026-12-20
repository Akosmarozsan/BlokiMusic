"""Sprint 8 (US-38, US-39) on the download page: BlokiMusic colour and the light / dark / OLED black choice."""
import pytest

from test_sprint6_site import _contrast, browser, open_page, shot, site  # noqa: F401  (fixtures)

BRAND_RGB = 'rgb(128, 162, 188)'


def choose(page, name):
    page.get_by_role('radio', name=name).click()


@pytest.mark.parametrize('theme', ['light', 'dark', 'oled'])
def test_download_button_is_the_brand_colour(browser, site, theme):  # noqa: F811
    ctx, page, errors = open_page(browser, site)
    page.evaluate(f"document.documentElement.dataset.theme = '{theme}'")
    bg = page.evaluate("getComputedStyle(document.getElementById('download')).backgroundColor")
    assert bg == BRAND_RGB
    assert _contrast(page, '.download') >= 4.5
    assert errors == []
    ctx.close()


def test_oled_is_true_black_and_remembered(browser, site):  # noqa: F811
    ctx, page, errors = open_page(browser, site, scheme='light')
    group = page.get_by_role('radiogroup', name='Téma')
    assert group.is_visible()
    assert page.get_by_role('radio', name='Világos téma').get_attribute('aria-checked') == 'true'
    choose(page, 'OLED fekete téma')
    root = page.locator('html')
    assert root.get_attribute('data-theme') == 'oled'
    assert page.get_by_role('radio', name='OLED fekete téma').get_attribute('aria-checked') == 'true'
    assert page.get_by_role('radio', name='Világos téma').get_attribute('aria-checked') == 'false'
    for sel in ('body', '.band', '.demo'):
        assert page.evaluate(f"getComputedStyle(document.querySelector('{sel}')).backgroundColor") in (
            'rgb(0, 0, 0)', 'rgba(0, 0, 0, 0)'), sel
    assert page.evaluate("getComputedStyle(document.body).backgroundColor") == 'rgb(0, 0, 0)'
    shot(page, 'web_oled.png')
    page.reload()
    page.wait_for_load_state('networkidle')
    assert page.locator('html').get_attribute('data-theme') == 'oled'      # kept over the system setting
    assert errors == []
    ctx.close()


def test_text_contrast_in_oled(browser, site):  # noqa: F811
    ctx, page, _ = open_page(browser, site)
    choose(page, 'OLED fekete téma')
    for sel in ('.hero h1', '.lead', '#meta', '.download', '.steps p', 'details p', 'footer span', '.top a.plain'):
        assert _contrast(page, sel) >= 4.5, sel
    ctx.close()


def test_theme_choice_works_with_the_keyboard(browser, site):  # noqa: F811
    ctx, page, _ = open_page(browser, site, scheme='dark')
    radios = page.get_by_role('radio')
    assert radios.count() == 3
    assert [r.get_attribute('tabindex') for r in radios.all()] == ['-1', '0', '-1']   # one tab stop
    page.get_by_role('radio', name='Sötét téma').focus()
    page.keyboard.press('ArrowRight')
    assert page.locator('html').get_attribute('data-theme') == 'oled'
    assert page.evaluate("document.activeElement.dataset.choice") == 'oled'
    page.keyboard.press('ArrowRight')                                     # wraps around
    assert page.locator('html').get_attribute('data-theme') == 'light'
    ctx.close()


def test_choice_saved_by_the_old_page_is_still_honoured(browser, site):  # noqa: F811
    ctx = browser.new_context(color_scheme='light', viewport={'width': 1280, 'height': 900})
    ctx.add_init_script("localStorage.setItem('mg-theme', 'dark')")
    page = ctx.new_page()
    page.route('https://api.github.com/**', lambda r: r.fulfill(status=404, body='{}'))
    page.goto(site)
    assert page.locator('html').get_attribute('data-theme') == 'dark'
    ctx.close()


def test_phone_header_fits_with_the_theme_choice(browser, site):  # noqa: F811
    ctx, page, _ = open_page(browser, site, width=375)
    assert page.evaluate('document.documentElement.scrollWidth') <= 375
    for r in page.get_by_role('radio').all():
        box = r.bounding_box()
        assert box['width'] >= 40 and box['height'] >= 40
    ctx.close()
