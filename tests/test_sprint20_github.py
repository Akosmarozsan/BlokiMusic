"""US-73: the bug report form on GitHub is valid, and what it tells the reporter to click exists in the program."""
import os

import pytest

yaml = pytest.importorskip('yaml')

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FORM = 'hibabejelentes.yml'


def read(*p):
    with open(os.path.join(ROOT, *p), encoding='utf-8') as f:
        return f.read()


@pytest.fixture
def form():
    return yaml.safe_load(read('.github', 'ISSUE_TEMPLATE', FORM))


def test_form_follows_githubs_rules(form):
    # GitHub drops a form with a mistake in it without a word; the rules are in its "Syntax for GitHub's form schema"
    assert form['name'] and form['description']
    fields = [f for f in form['body'] if f['type'] != 'markdown']
    assert {f['type'] for f in fields} <= {'textarea', 'input', 'upload'}
    assert all(f['attributes']['value'] for f in form['body'] if f['type'] == 'markdown')
    for key in (lambda f: f['id'], lambda f: f['attributes']['label']):
        assert len({key(f) for f in fields}) == len(fields)
    assert form['labels'] == ['bug']        # one of the labels the repository has


def test_only_what_everybody_knows_is_required(form):
    assert [f['id'] for f in form['body'] if f.get('validations', {}).get('required')] == ['tortent', 'verzio']


def test_reporter_is_warned_that_it_is_public(form):
    by_id = {f.get('id'): f['attributes'] for f in form['body']}
    assert 'nyilvános' in by_id[None]['value']
    assert 'nyilvános' in by_id['naplo']['description']


def test_form_names_what_the_program_has(form):
    from blokimusic.core.log import FILE_NAME
    text = ' '.join(f['attributes'].get('description', '') + f['attributes'].get('value', '') for f in form['body'])
    gui = read('blokimusic', 'gui', 'pages.py') + read('blokimusic', 'gui', 'error_dialog.py')
    for button in ('Motor frissítése', 'Részletek', 'Másolás', 'Napló megnyitása'):
        assert button in text and f"QPushButton(tr('{button}'))" in gui
    assert rf'%APPDATA%\BlokiMusic\{FILE_NAME}' in text
    assert "setWindowTitle(f'BlokiMusic {__version__}')" in read('blokimusic', 'gui', 'main_window.py')


def test_readme_leads_to_the_form():
    assert f'https://github.com/Akosmarozsan/BlokiMusic/issues/new?template={FORM}' in read('README.md')
