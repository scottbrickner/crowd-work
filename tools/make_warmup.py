"""Build every crowd-work warm-up from tools/warmups/*.json + tools/warmup-shell.html,
and write the catalog into index.html (the hub). One shell, many decks: never hand-edit
the generated .html files. Usage: python3 tools/make_warmup.py   (from the repo root)"""
import json, glob, os, html
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIVE_V = '4'   # bump on every live.js change (cache tag)
CATS = ['popculture', 'icebreaker', 'handsup', 'trivia', 'teambattle', 'bridge']
shell = open(os.path.join(ROOT, 'tools', 'warmup-shell.html'), encoding='utf-8').read()
catalog = []
for path in sorted(glob.glob(os.path.join(ROOT, 'tools', 'warmups', '*.json'))):
    w = json.load(open(path, encoding='utf-8'))
    m, t = w['meta'], w['theme']
    assert m['cat'] in CATS, f"{w['id']}: unknown category {m['cat']}"
    short = sum(1 for s in w['slides'] if s.get('short'))
    assert w['slides'][0].get('short'), f"{w['id']}: the 5-minute cut must start with the first slide"
    assert 5 <= short <= 8, f"{w['id']}: the 5-minute cut needs 5-8 slides marked short (has {short})"
    assert len(w['slides']) >= 10, f"{w['id']}: the 10-minute version needs at least 10 slides"
    # Standalone by default; the hub (or a link) sets #room=... at run time.
    deck = {'id': w['id'], 'acc': t['acc'], 'kick': w['kick'], 'room': 'solo', 'teams': False,
            'meta': {k: m[k] for k in ('cat', 'needsPhones', 'refreshed', 'howTo')}, 'slides': w['slides']}
    js = json.dumps(deck, ensure_ascii=False).replace('</', '<\\/')
    out = shell
    for k, v in [('DECK', js), ('TITLE', html.escape(w['title'])), ('DATEPILL', w['datePill']), ('FOOT', w['foot']),
                 ('KICK', w['kick']), ('GRAD', t['grad']), ('GLOW', t['glow']), ('BG', t['bg']), ('ACC', t['acc']),
                 ('INK', t['ink']), ('TOP1', t['top1']), ('BAD', t['bad']), ('LIVEV', LIVE_V)]:
        out = out.replace('{{' + k + '}}', v)
    assert '{{' not in out, f"{w['id']}: unfilled placeholder"
    open(os.path.join(ROOT, w['id'] + '.html'), 'w', encoding='utf-8').write(out)
    catalog.append({'id': w['id'], 'file': w['id'] + '.html', 'title': w['title'], 'kick': w['kick'], 'blurb': m.get('blurb', ''),
                    'cat': m['cat'], 'short': short, 'needsPhones': m['needsPhones'], 'refreshed': m['refreshed'],
                    'evergreen': bool(m.get('evergreen')), 'howTo': m['howTo'], 'acc': t['acc'], 'bg': t['bg'], 'slides': len(w['slides'])})
# The hub carries its own copy of the catalog, so it works offline and from file:// too.
import re
hub_path = os.path.join(ROOT, 'index.html')
hub = open(hub_path, encoding='utf-8').read()
cat_js = json.dumps(catalog, ensure_ascii=False).replace('</', '<\\/')
hub, n = re.subn(r'/\*CATALOG\*/.*?/\*END\*/', lambda m: '/*CATALOG*/' + cat_js + '/*END*/', hub, flags=re.S)
assert n == 1, 'hub catalog marker missing'
open(hub_path, 'w', encoding='utf-8').write(hub)
print('built', len(catalog), 'warm-ups:', ', '.join(c['id'] for c in catalog))
