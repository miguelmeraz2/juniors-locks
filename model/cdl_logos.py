"""v0.21.6 CDL team logos from Liquipedia, cached locally for the CDL pages.

Run: bash refresh_cdl_logos.command   (also runs at the end of refresh_cdl.command)

How it works, using only Liquipedia's MediaWiki API with action=query (the same
User-Agent, contact and 2-second pace as model/cdl_data.py):
 1. For each team, read its team template, e.g. "Template:TeamTemplate/toronto ultra"
    (team codes such as "tor" are tried too; redirects are followed).
 2. Take the template's image (light mode) and imagedark (dark mode) file names.
 3. Ask the API for each file's URL (a 128 px thumbnail) and download it once into
    model/cdl_logos/. Files already downloaded are reused unless --refresh is given.
 4. Write model/cdl_logos.json, which the CDL page reads. Teams with no logo keep
    the three-letter badge.

Logos are trademarks of their teams. They are downloaded for display on this local
site only; don't publish them. The page credits Liquipedia as the source.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import pathlib
import re
import sys
import time
import urllib.parse
import urllib.request

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import cdl_data as D  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent
RESULTS = ROOT / 'cdl_results.json'
OUT = ROOT / 'cdl_logos.json'
LOGO_DIR = ROOT / 'cdl_logos'
PREFIX = 'Template:TeamTemplate/'
FIELD = re.compile(r'\|\s*(image|imagedark|legacyimage|legacyimagedark)\s*=\s*([^|\n}]*)', re.I)
REDIRECT = re.compile(r'^\s*#redirect\s*\[\[([^\]|#]+)', re.I)
EXTS = {'.png', '.svg', '.jpg', '.jpeg', '.webp', '.gif'}


def slug(name: str) -> str:
    return re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-') or 'team'


def candidates(name: str) -> list[str]:
    """Template titles to try for a team, best first."""
    out = [name.lower()]
    out += sorted(c for c, n in D.TEAM_CODES.items() if n == name and ' ' not in c)
    if re.fullmatch(r'[A-Z0-9]{2,5}', name):  # unknown code shown in capitals, e.g. HOU
        out.append(name.lower())
    seen, titles = set(), []
    for c in out:
        t = PREFIX + c
        if t not in seen:
            seen.add(t)
            titles.append(t)
    return titles


def parse_template(text: str) -> dict[str, str]:
    """Image file names from a TeamTemplate's wikitext: {'light': ..., 'dark': ...}."""
    f = {}
    for k, v in FIELD.findall(text or ''):
        v = re.sub(r'^\s*(file|image):', '', v.strip(), flags=re.I).strip()
        if v and k.lower() not in f:
            f[k.lower()] = v
    light = f.get('image') or f.get('legacyimage') or ''
    dark = f.get('imagedark') or f.get('legacyimagedark') or ''
    return {'light': light, 'dark': dark or light} if light or dark else {}


def redirect_target(text: str) -> str | None:
    m = REDIRECT.match(text or '')
    return m.group(1).strip() if m else None


def normalise_title(t: str) -> str:
    # MediaWiki capitalises the first letter after the namespace and uses spaces.
    t = t.replace('_', ' ').strip()
    ns, _, rest = t.partition(':')
    return f'{ns}:{rest[:1].upper()}{rest[1:]}' if rest else t


def templates(client, titles: list[str], log=print) -> dict[str, str]:
    """Wikitext for each requested title (normalised), following one level of redirect."""
    got = client.wikitext(titles)
    got = {normalise_title(k): v for k, v in got.items()}
    follow = {t: redirect_target(v) for t, v in got.items() if redirect_target(v)}
    if follow:
        more = {normalise_title(k): v for k, v in client.wikitext(sorted({normalise_title(x) for x in follow.values()})).items()}
        for t, target in follow.items():
            got[t] = more.get(normalise_title(target), '')
    return got


def file_urls(client, files: list[str]) -> dict[str, str]:
    """Thumbnail (or original) URL for each file name; files the wiki lacks are left out."""
    found = {}
    for i in range(0, len(files), 50):
        batch = files[i:i + 50]
        d = client.get({'action': 'query', 'prop': 'imageinfo', 'iiprop': 'url', 'iiurlwidth': 128,
                        'titles': '|'.join('File:' + f for f in batch)})
        for p in d.get('query', {}).get('pages', []):
            info = (p.get('imageinfo') or [{}])[0]
            url = info.get('thumburl') or info.get('url')
            if url:
                found[normalise_title(p['title'])] = url
    return {f: found[normalise_title('File:' + f)] for f in files if normalise_title('File:' + f) in found}


def download(client, url: str, dest: pathlib.Path) -> None:
    wait = D.MIN_INTERVAL - (time.monotonic() - client.last)
    if wait > 0:
        time.sleep(wait)
    req = urllib.request.Request(url, headers={'User-Agent': client.ua})
    with urllib.request.urlopen(req, timeout=60) as r:
        data = r.read()
    client.last = time.monotonic()
    if not data:
        raise ValueError('empty image')
    tmp = dest.with_suffix(dest.suffix + '.part')
    tmp.write_bytes(data)
    tmp.replace(dest)


def teams_to_fetch(results: dict, everyone: bool) -> list[str]:
    names = {m[k] for m in results.get('upcoming', []) for k in ('team1', 'team2')}
    names |= {t['team'] for t in results.get('teams', []) if everyone or t.get('active')}
    return sorted(n for n in names if n)


def build(client, teams: list[str], old: dict, refresh: bool, log=print) -> dict:
    LOGO_DIR.mkdir(exist_ok=True)
    tried = {t: candidates(t) for t in teams}
    text = templates(client, sorted({c for cs in tried.values() for c in cs}), log)
    files = {}
    for t, cs in tried.items():
        for c in cs:
            f = parse_template(text.get(normalise_title(c), ''))
            if f:
                files[t] = {**f, 'template': c}
                break
    urls = file_urls(client, sorted({v for f in files.values() for v in (f['light'], f['dark']) if v}))
    out, missing = {}, []
    for t in teams:
        f = files.get(t)
        if not f:
            missing.append(t)
            continue
        entry = {'template': f['template']}
        for mode in ('light', 'dark'):
            name = f[mode]
            url = urls.get(name)
            if not url:
                continue
            ext = pathlib.PurePosixPath(urllib.parse.urlparse(url).path).suffix.lower()
            ext = ext if ext in EXTS else '.png'
            dest = LOGO_DIR / f'{slug(t)}-{mode}{ext}'
            if f['dark'] == f['light'] and mode == 'dark' and 'light' in entry:
                entry['dark'] = entry['light']
                continue
            if refresh or not dest.exists():
                try:
                    download(client, url, dest)
                except Exception as e:  # keep going; the badge is shown instead
                    log(f'  {t}: could not download {name}: {e}')
                    continue
            entry[mode] = 'model/cdl_logos/' + dest.name
            entry[mode + '_file'] = name
        if 'light' in entry or 'dark' in entry:
            entry.setdefault('dark', entry.get('light'))
            entry.setdefault('light', entry.get('dark'))
            out[t] = entry
        else:
            missing.append(t)
    # Keep logos downloaded earlier for teams not looked up this time.
    for t, e in (old.get('teams') or {}).items():
        if t not in out and t not in teams:
            out[t] = e
    return {
        'schema_version': 1,
        'generated_at': dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds'),
        'source': 'Liquipedia Call of Duty wiki team templates (https://liquipedia.net/callofduty)',
        'note': 'Team logos are trademarks of their owners, downloaded for display on this local site only. Do not publish them.',
        'teams': dict(sorted(out.items())),
        'missing': sorted(set(missing)),
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description='Download CDL team logos from Liquipedia for the CDL pages.')
    ap.add_argument('--all', action='store_true', help='every team in the results file, not just current ones')
    ap.add_argument('--refresh', action='store_true', help='download logo files again even if present')
    a = ap.parse_args(argv)
    if not RESULTS.exists():
        print('No model/cdl_results.json yet; run bash refresh_cdl.command first.')
        return 1
    results = json.loads(RESULTS.read_text())
    old = json.loads(OUT.read_text()) if OUT.exists() else {}
    src = json.loads(D.SOURCES.read_text()) if D.SOURCES.exists() else D.DEFAULT_SOURCES
    client = D.Client(src.get('wiki', 'callofduty'), D.contact())
    client.ua = client.ua.replace('0.21.4', '0.21.6')
    teams = teams_to_fetch(results, a.all)
    print(f'CDL logos: looking up {len(teams)} teams on Liquipedia (about 2 seconds per request)…')
    out = build(client, teams, old, a.refresh)
    tmp = OUT.with_suffix('.json.part')
    tmp.write_text(json.dumps(out, indent=1))
    tmp.replace(OUT)
    print(f'CDL logos: {len(out["teams"])} teams with a logo; no logo found for {len(out["missing"])}'
          + (': ' + ', '.join(out['missing']) if out['missing'] else ''))
    return 0


if __name__ == '__main__':
    sys.exit(main())
