"""v0.21.6: CDL logo lookup, with a fake Liquipedia client (no network)."""
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'model'))
import cdl_logos as L  # noqa: E402

PAGES = {
    'Template:TeamTemplate/toronto ultra': '{{TeamTemplate\n|name=Toronto Ultra\n|image=Toronto Ultra 2020 lightmode.png\n|imagedark=Toronto Ultra 2020 darkmode.png\n|link=Toronto Ultra\n}}',
    'Template:TeamTemplate/optic texas': '{{TeamTemplate|name=OpTic Texas|image=File:OpTic Texas allmode.png|imagedark=|link=OpTic Texas}}',
    'Template:TeamTemplate/hou': '#REDIRECT [[Template:TeamTemplate/houston test]]',
    'Template:TeamTemplate/houston test': '{{TeamTemplate|name=Houston Test|image=Houston_test logo.png}}',
    'Template:TeamTemplate/broken files': '{{TeamTemplate|name=Broken|image=Missing on wiki.png}}',
}
FILES = {'File:Toronto Ultra 2020 lightmode.png', 'File:Toronto Ultra 2020 darkmode.png',
         'File:OpTic Texas allmode.png', 'File:Houston test logo.png'}


class Fake:
    ua = 'JuniorsLocks/test'
    last = 0.0

    def __init__(self):
        self.calls = []

    def wikitext(self, titles):
        self.calls.append(('wikitext', list(titles)))
        return {t: PAGES[t] for t in titles if t in PAGES}

    def get(self, params):
        self.calls.append(('get', params['titles']))
        pages = []
        for t in params['titles'].split('|'):
            n = L.normalise_title(t)
            p = {'title': n}
            if n in FILES:
                p['imageinfo'] = [{'url': 'https://liquipedia.net/commons/images/x/' + n[5:].replace(' ', '_'),
                                   'thumburl': 'https://liquipedia.net/commons/images/thumb/x/' + n[5:].replace(' ', '_') + '/128px.png'}]
            pages.append(p)
        return {'query': {'pages': pages}}


def test_parse_template_fields():
    assert L.parse_template(PAGES['Template:TeamTemplate/toronto ultra']) == {
        'light': 'Toronto Ultra 2020 lightmode.png', 'dark': 'Toronto Ultra 2020 darkmode.png'}
    # Empty imagedark falls back to the light image; "File:" prefix is dropped.
    assert L.parse_template(PAGES['Template:TeamTemplate/optic texas']) == {
        'light': 'OpTic Texas allmode.png', 'dark': 'OpTic Texas allmode.png'}
    assert L.parse_template('{{TeamTemplate|name=x}}') == {}
    assert L.redirect_target('#REDIRECT [[Template:TeamTemplate/a b]]') == 'Template:TeamTemplate/a b'


def test_candidates_use_codes():
    c = L.candidates('Toronto Ultra')
    assert c[0] == 'Template:TeamTemplate/toronto ultra' and 'Template:TeamTemplate/tor' in c
    assert L.candidates('HOU') == ['Template:TeamTemplate/hou']


def test_build_downloads_and_falls_back(tmp_path, monkeypatch):
    monkeypatch.setattr(L, 'LOGO_DIR', tmp_path / 'cdl_logos')
    got = []

    def fake_download(client, url, dest):
        got.append(url)
        dest.write_bytes(b'png')

    monkeypatch.setattr(L, 'download', fake_download)
    out = L.build(Fake(), ['Toronto Ultra', 'OpTic Texas', 'HOU', 'Broken Files', 'Nobody FC'], {}, refresh=False, log=lambda *a: None)
    t = out['teams']
    assert t['Toronto Ultra']['light'] == 'model/cdl_logos/toronto-ultra-light.png'
    assert t['Toronto Ultra']['dark'] == 'model/cdl_logos/toronto-ultra-dark.png'
    assert t['OpTic Texas']['light'] == t['OpTic Texas']['dark']  # one file used for both modes
    assert t['HOU']['template'] == 'Template:TeamTemplate/hou'  # redirect followed
    assert out['missing'] == ['Broken Files', 'Nobody FC']
    assert len(got) == 4 and all(u.endswith('/128px.png') for u in got)
    for e in t.values():
        for m in ('light', 'dark'):
            assert (tmp_path / 'cdl_logos' / pathlib.Path(e[m]).name).exists()
    # Second run reuses files already on disk.
    got.clear()
    L.build(Fake(), ['Toronto Ultra'], out, refresh=False, log=lambda *a: None)
    assert got == []
    json.dumps(out)


def test_shipped_manifest_is_empty_and_valid():
    d = json.loads((ROOT / 'model' / 'cdl_logos.json').read_text())
    assert d['schema_version'] == 1 and isinstance(d['teams'], dict)
