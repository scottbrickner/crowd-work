"""Pre-push tests for crowd-work (+ the crowd-warmup stubs). Serves both repos under the real
GitHub Pages origin (https://scottbrickner.github.io) via request routing, and a fake Genially host
(https://view.genial.ly) so iframe storage partitioning is real, not simulated.

Usage:
  PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers python3 tools/test_crowd.py <crowd-work dir> <crowd-warmup dir> <out dir>
Checks: layout at 1x/1.25x/1.5x/2x · hub · notes pane + pop-out · hash rooms · CW_JOIN · phone vote round trip
(mocked cw_* RPCs, _t stamped) · redirect stubs · cross-repo room carry · same-place rule in Genially · regression.
"""
import json, os, re, sys, mimetypes
from playwright.sync_api import sync_playwright

CW, OLD, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
os.makedirs(OUT, exist_ok=True)
GH = 'https://scottbrickner.github.io/'
GEN = 'https://view.genial.ly/'
problems, notes = [], []

def bad(msg): problems.append(msg); print('  ✗', msg)
def ok(msg): notes.append(msg); print('  ✓', msg)

# ---------- mocked Supabase: each new room gets a new code so "new room" is detectable ----------
DB = {'rooms': 0, 'state': {}, 'votes': {}, 'n': 0}
def rpc(route):
    fn = route.request.url.rsplit('/', 1)[-1]
    b = json.loads(route.request.post_data or '{}')
    j = lambda v: route.fulfill(status=200, body=json.dumps(v), content_type='application/json')
    if fn == 'cw_create_room': DB['rooms'] += 1; return j('RM%02d' % DB['rooms'])  # 4 chars, like real codes
    if fn == 'cw_set_state':
        DB['n'] += 1; DB['state'][b['p_code']] = dict(b['p_state'], _t=DB['n'])  # _t stamp or phones never re-render
        return route.fulfill(status=204, body='')
    if fn == 'cw_get_state': return j(DB['state'].get(b['p_code']))
    if fn == 'cw_join': return route.fulfill(status=204, body='')
    if fn == 'cw_vote':
        st = DB['state'].get(b['p_code']) or {}
        if not (0 <= b['p_choice'] <= 9):  # the real cw_votes table has a 0-9 check constraint
            return route.fulfill(status=400, body=json.dumps({'message': 'violates check constraint "cw_votes_choice_check"'}))
        if not st.get('open') or not (0 <= b['p_choice'] < len(st.get('opts', []))):
            return route.fulfill(status=400, body=json.dumps({'message': 'closed or out of range'}))
        DB['votes'].setdefault(b['p_qkey'], {})[b['p_voter']] = b['p_choice']; return route.fulfill(status=204, body='')
    if fn == 'cw_counts':
        v = DB['votes'].get(b['p_qkey'], {}); c = {}
        for ch in v.values(): c[str(ch)] = c.get(str(ch), 0) + 1
        return j({'total': len(v), 'counts': c})
    if fn == 'cw_scores': return j({'teams': [{'team': k, 'points': 0, 'players': 0} for k in range(4)], 'rounds': 0})
    return route.fulfill(status=404, body='')

# ---------- static hosting: /crowd-work/* and /crowd-warmup/* on the GitHub Pages origin ----------
FIXTURES = {}
def pages(route):
    path = route.request.url.split('://', 1)[1].split('/', 1)[1].split('?')[0].split('#')[0]
    if path in FIXTURES: return route.fulfill(status=200, body=FIXTURES[path], content_type='text/html')
    for prefix, root in (('crowd-work/', CW), ('crowd-warmup/', OLD)):
        if path.startswith(prefix):
            f = os.path.join(root, path[len(prefix):] or 'index.html')
            if os.path.isdir(f): f = os.path.join(f, 'index.html')
            if os.path.isfile(f):
                return route.fulfill(status=200, body=open(f, 'rb').read(), content_type=mimetypes.guess_type(f)[0] or 'text/html')
    return route.fulfill(status=404, body='not found: ' + path)
def genially(route):  # a fake Genially slide: one iframe, src from the query
    src = route.request.url.split('src=', 1)[1] if 'src=' in route.request.url else ''
    from urllib.parse import unquote
    return route.fulfill(status=200, content_type='text/html', body=f'<!doctype html><body style="margin:0;background:#222"><iframe id="f" src="{unquote(src)}" style="width:1280px;height:720px;border:0"></iframe></body>')

def context(br, **kw):
    c = br.new_context(**kw)
    c.route('**/rest/v1/rpc/**', rpc)
    c.route(re.compile(r'https://fonts\.(googleapis|gstatic)\.com/.*'), lambda r: r.abort())
    c.route('https://scottbrickner.github.io/**', pages)
    c.route('https://view.genial.ly/**', genially)
    return c

def errs(pg, bucket):
    pg.on('pageerror', lambda e: bucket.append(str(e)))
    pg.on('console', lambda m: bucket.append(m.text) if m.type == 'error' and 'net::ERR_FAILED' not in m.text else None)

WARMUPS = [w['id'] for w in json.loads(re.search(r'/\*CATALOG\*/(.*?)/\*END\*/', open(os.path.join(CW, 'index.html')).read(), re.S).group(1))]

def launch(p):
    """Playwright turns OFF third-party storage partitioning by default; real Chrome has it on.
    Relaunch without that opt-out so Genially embeds behave like the real thing."""
    import playwright as _pw
    js = open(os.path.join(os.path.dirname(_pw.__file__), 'driver/package/lib/coreBundle.js')).read()
    i = js.find('disabledFeatures = ['); k = js.find('].filter(Boolean)', i)
    feats = re.findall(r'^\s*"([^"]+)",?\s*$', js[i:k], re.M)
    if 'ThirdPartyStoragePartitioning' not in feats: return p.chromium.launch()
    return p.chromium.launch(ignore_default_args=['--disable-features=' + ','.join(feats)],
                             args=['--disable-features=' + ','.join(f for f in feats if f != 'ThirdPartyStoragePartitioning')])

with sync_playwright() as p:
    br = launch(p)

    # ===== 1. layout: every slide of every warm-up, fully revealed, at 4 display scales =====
    print('1 · layout')
    for scale in (1, 1.25, 1.5, 2):
        ctx = context(br, viewport={'width': 1280, 'height': 720}, device_scale_factor=scale)
        for wid in WARMUPS:
            pg = ctx.new_page(); e = []; errs(pg, e)
            pg.goto(GH + f'crowd-work/{wid}.html'); pg.wait_for_timeout(300)
            n = pg.evaluate('window.DECK.slides.length')
            for k in range(n):
                pg.keyboard.press('a'); pg.wait_for_timeout(450)
                over = pg.evaluate("""() => { const c = document.querySelector('.card'); return c.scrollHeight - c.clientHeight; }""")
                if over > 2: bad(f'{wid} slide {k+1} overflows its card by {over}px at {scale}x')
                if k == 0:
                    tall = pg.evaluate("Math.max(...[...document.querySelectorAll('.nav .btn')].map(b => b.offsetHeight))")
                    if tall > 56: bad(f'{wid}: nav buttons wrap ({tall}px tall) at {scale}x')
                if scale == 1 and k in (0, n // 2, n - 1): pg.screenshot(path=f'{OUT}/L_{wid}_{k+1:02d}.png')
                pg.keyboard.press('ArrowRight'); pg.wait_for_timeout(120)
            if e: bad(f'{wid} console errors at {scale}x: {e[:2]}')
            pg.close()
        # hub at laptop and 1080p sizes
        for w, h in ((1280, 800), (1920, 1080)):
            pg = ctx.new_page(); e = []; errs(pg, e); pg.set_viewport_size({'width': w, 'height': h})
            pg.goto(GH + 'crowd-work/'); pg.wait_for_timeout(400)
            ow = pg.evaluate('document.documentElement.scrollWidth - innerWidth')
            if ow > 0: bad(f'hub scrolls sideways by {ow}px at {w}x{h} {scale}x')
            if scale in (1, 1.5): pg.screenshot(path=f'{OUT}/H_hub_{w}_{scale}x.png', full_page=True)
            if e: bad(f'hub console errors: {e[:2]}')
            pg.close()
        ctx.close()
    ok('layout pass done (4 scales)')

    # ===== 2. hub behaviour =====
    print('2 · hub')
    ctx = context(br, viewport={'width': 1440, 'height': 900})
    pg = ctx.new_page()
    pg.goto(GH + 'crowd-work/'); pg.wait_for_timeout(300)
    if pg.locator('.card').count() != len(WARMUPS): bad('hub does not list every warm-up')
    if pg.get_attribute('[data-room="none"]', 'aria-pressed') != 'true': bad('hub does not default to Standalone')
    if pg.is_visible('#samePlace'): bad('same-place warning shows for standalone')
    pg.click('#linkedToggle'); pg.click('[data-room="glycemic"]')
    if not pg.is_visible('#samePlace'): bad('same-place warning missing for a linked session')
    pg.screenshot(path=f'{OUT}/H_hub_linked.png', full_page=True)
    pg.click('[data-cat="bridge"]')
    if 'Bridge warm-ups get written' not in pg.inner_text('#cards'): bad('bridge empty state missing')
    pg.click('[data-cat="all"]'); pg.click('[data-len="5"]')
    if pg.locator('.card').count() != len(WARMUPS): bad('5-min should still list every warm-up')
    if '5 min · 7 slides' not in pg.inner_text('.card[data-id="movies-in-theaters"]'): bad('5-min tag/slide count missing')
    pg.locator('.card[data-id="movies-in-theaters"] .run').click(); pg.wait_for_load_state(); pg.wait_for_timeout(400)
    if not pg.url.endswith('movies-in-theaters.html#room=glycemic&len=5'): bad('5-min Run hash wrong: ' + pg.url)
    pg.keyboard.press('m'); pg.wait_for_timeout(200)
    if pg.locator('.mi').count() != 7: bad('5-min cut should play 7 slides, got %d' % pg.locator('.mi').count())
    pg.keyboard.press('Escape'); pg.keyboard.press('n'); pg.wait_for_timeout(150)
    if '5-minute version' not in pg.inner_text('.notes').lower(): bad('notes do not say which cut is playing')
    pg.go_back(); pg.wait_for_timeout(300); pg.click('[data-len="10"]')
    pg.locator('.card[data-id="movies-in-theaters"] .run').click(); pg.wait_for_load_state(); pg.wait_for_timeout(400)
    if not pg.url.endswith('movies-in-theaters.html#room=glycemic'): bad('Run did not carry the room: ' + pg.url)
    pg.keyboard.press('m'); pg.wait_for_timeout(200)
    if pg.locator('.mi').count() != 14: bad('10-min version should play all 14 slides')
    info = pg.evaluate('CWLIVE.info()')
    if info != {'room': 'glycemic', 'teams': False, 'code': None}: bad(f'glycemic room info wrong: {info}')
    pg.go_back(); pg.wait_for_timeout(300)
    if pg.get_attribute('[data-room="glycemic"]', 'aria-pressed') != 'true': bad('hub forgot the room choice')
    if 'Ran today' not in pg.inner_text('.card[data-id="movies-in-theaters"]'): bad('Ran today tag missing')
    # stale marker: fake a date 70 days ago
    pg.evaluate("""() => { window.CATALOG.filter(w => !w.evergreen)[0].refreshed = new Date(Date.now()-70*864e5).toISOString().slice(0,10); }""")
    pg.click('[data-cat="popculture"]'); pg.wait_for_timeout(100)
    if 'Stale' not in pg.inner_text('#cards'): bad('stale (>60 days) marker missing')
    ctx.close(); ok('hub: default, linked warning, filters, run hash, memory, stale marker')

    # ===== 3. hash rooms + notes pane + pop-out =====
    print('3 · hash rooms, notes')
    ctx = context(br, viewport={'width': 1280, 'height': 720})
    cases = [('movies-in-theaters.html', 'standalone', False, 'cw_host_solo'),
             ('movies-in-theaters.html#room=none', 'standalone', False, 'cw_host_solo'),
             ('movies-in-theaters.html#room=pco', 'pco', True, 'cw_host'),
             ('movies-in-theaters.html#room=pac', 'pac', False, 'cw_host_pac'),
             ('movies-in-theaters.html?room=glycemic', 'glycemic', False, 'cw_host_glycemic'),
             ('new-hire-warmup.html#room=pco&teams=off', 'pco', False, 'cw_host'),
             ('trending-tv-series.html#room=glycemic&teams=on', 'glycemic', True, 'cw_host_glycemic')]
    for path, room, teams, key in cases:
        pg = ctx.new_page(); pg.goto(GH + 'crowd-work/' + path); pg.wait_for_timeout(300)
        pg.keyboard.press('p'); pg.wait_for_timeout(500)
        i = pg.evaluate('CWLIVE.info()'); stored = pg.evaluate(f'!!localStorage.getItem("{key}")')
        if i['room'] != room or i['teams'] != teams or not stored: bad(f'{path}: got {i}, key {key} stored={stored}')
        if pg.is_visible('.bbtn') != teams: bad(f'{path}: scoreboard button visibility wrong')
        pg.evaluate('localStorage.clear()'); pg.close()
    ok('hash/query room + teams parsing (7 cases)')

    pg = ctx.new_page(); pg.goto(GH + 'crowd-work/movies-in-theaters.html'); pg.wait_for_timeout(300)
    k = pg.evaluate("window.DECK.slides.findIndex(s => s.t === 'trivia')")
    pg.keyboard.press('m'); pg.locator('.mi').nth(k).click(); pg.wait_for_timeout(300)
    ans = pg.evaluate(f"(() => {{ const s = window.DECK.slides[{k}]; return s.o[s.a][1]; }})()")
    pg.keyboard.press('n'); pg.wait_for_timeout(250)
    if not pg.is_visible('.notes') or pg.is_visible('.notes .a'): bad('N should open notes with the answer hidden')
    pg.screenshot(path=f'{OUT}/N_notes_closed_answer.png')
    pg.keyboard.press('n'); pg.wait_for_timeout(200)
    if not pg.is_visible('.notes .a') or ans not in pg.inner_text('.notes .a'): bad('second N should show the answer')
    pg.screenshot(path=f'{OUT}/N_notes_answer.png')
    pg.keyboard.press('ArrowRight'); pg.wait_for_timeout(200)
    pg.keyboard.press('ArrowRight'); pg.wait_for_timeout(200)
    if pg.is_visible('.notes .a'): bad('answer stayed visible after moving to the next slide')
    pg.keyboard.press('n'); pg.wait_for_timeout(150)
    if pg.evaluate("document.querySelector('.notes .nshow') !== null"):
        pg.keyboard.press('n'); pg.wait_for_timeout(150)
    if pg.is_visible('.notes'):
        pg.keyboard.press('n'); pg.wait_for_timeout(150)
    if pg.is_visible('.notes'): bad('N did not close notes')
    pg.keyboard.press('n')
    with pg.expect_popup() as pi: pg.click('.npop')
    pop = pi.value; pop.wait_for_timeout(300)
    t1 = pop.inner_text('#b')
    pg.keyboard.press('m'); pg.locator('.mi').nth(k).click(); pg.wait_for_timeout(300)
    t2 = pop.inner_text('#b')
    if t1 == t2 or ('slide %d' % (k + 1)) not in t2.lower(): bad('pop-out notes did not follow the slide')
    if pop.is_visible('.a'): bad('pop-out shows the answer before it is asked for')
    pop.click('.nshow'); pop.wait_for_timeout(100)
    if ans not in pop.inner_text('.a'): bad('pop-out answer missing')
    pop.screenshot(path=f'{OUT}/N_popout.png')
    ctx.close(); ok('notes: N cycle, answer hidden until asked, pop-out follows slides')

    # ===== 4. CW_JOIN override (a deck in another repo) =====
    print('4 · CW_JOIN')
    src = open(os.path.join(CW, 'movies-in-theaters.html')).read()
    FIXTURES['rn-onboarding/fixture.html'] = src.replace('<script src="vendor/qrcode.js"></script><script src="live.js?v=4"></script>',
        '<script>window.CW_JOIN="https://scottbrickner.github.io/crowd-work/join.html"</script>'
        '<script src="https://scottbrickner.github.io/crowd-work/vendor/qrcode.js"></script><script src="https://scottbrickner.github.io/crowd-work/live.js?v=4"></script>')
    ctx = context(br, viewport={'width': 1280, 'height': 720})
    pg = ctx.new_page(); pg.goto(GH + 'rn-onboarding/fixture.html#room=pac'); pg.wait_for_timeout(300)
    pg.keyboard.press('p'); pg.wait_for_timeout(500)
    if pg.inner_text('.jurl') != 'scottbrickner.github.io/crowd-work/join.html': bad('CW_JOIN ignored: ' + pg.inner_text('.jurl'))
    pg2 = ctx.new_page(); pg2.goto(GH + 'crowd-work/movies-in-theaters.html#room=pac'); pg2.wait_for_timeout(300)
    pg2.keyboard.press('p'); pg2.wait_for_timeout(400)
    if pg2.inner_text('.jurl') != 'scottbrickner.github.io/crowd-work/join.html': bad('default JOIN changed: ' + pg2.inner_text('.jurl'))
    if pg.inner_text('.jcode') != pg2.inner_text('.jcode'): bad('cross-repo (same origin) room did not carry')
    ctx.close(); ok('CW_JOIN override + default; same-origin room carries across repos')

    # ===== 5. phones: join, vote, reveal (mock stamps _t) =====
    print('5 · phones')
    hctx = context(br, viewport={'width': 1280, 'height': 720}); host = hctx.new_page(); he = []; errs(host, he)
    host.goto(GH + 'crowd-work/movies-in-theaters.html#room=glycemic'); host.wait_for_timeout(300)
    host.keyboard.press('p'); host.wait_for_timeout(600); code = host.inner_text('.jcode'); host.click('.jclose')
    host.screenshot(path=f'{OUT}/P_host_qr_closed.png')
    poll_k = host.evaluate("window.DECK.slides.findIndex(s => s.t === 'poll')")
    host.keyboard.press('m'); host.locator('.mi').nth(poll_k).click(); host.wait_for_timeout(1800)
    phones = []
    for v in range(3):
        c = context(br, viewport={'width': 390, 'height': 760}); ph = c.new_page(); ph.goto(GH + f'crowd-work/join.html?c={code}'); phones.append(ph)
    for j, ph in enumerate(phones):
        btns = ph.locator('.opts button.o')
        for _ in range(4):
            if btns.count(): break
            ph.wait_for_timeout(1000)
        if not btns.count(): bad(f'phone {j} saw no options'); continue
        btns.nth(0 if j < 2 else 1).click(); ph.wait_for_timeout(250)
    phones[0].screenshot(path=f'{OUT}/P_phone_voted.png')
    host.wait_for_timeout(1800); host.keyboard.press('ArrowRight'); host.wait_for_timeout(1800)
    txt = host.inner_text('.card')
    if '67%' not in txt or '33%' not in txt: bad('host bars after reveal wrong: ' + txt[:160])
    host.screenshot(path=f'{OUT}/P_host_reveal.png')
    if he: bad(f'host errors: {he[:2]}')
    hctx.close(); ok('3 phones voted; host shows 67% / 33% after reveal')

    # ===== 6. redirect stubs in crowd-warmup =====
    print('6 · stubs')
    ctx = context(br, viewport={'width': 1280, 'height': 720})
    stubs = [('movies-in-theaters.html', 'movies-in-theaters.html#room=pco'),
             ('movies-in-theaters.html#room=glycemic', 'movies-in-theaters.html#room=glycemic'),
             ('movies-in-theaters.html?room=pac&teams=off', 'movies-in-theaters.html#room=pco&room=pac&teams=off'),
             ('movies-no2.html', 'movies-in-theaters.html#room=glycemic'),
             ('music-pac.html', 'hottest-music-hit.html#room=pac'),
             ('trending-tv-series.html', 'trending-tv-series.html#room=pco'),
             ('hottest-music-hit.html', 'hottest-music-hit.html#room=pco')]
    # Only files that crowd-warmup has actually turned into redirect stubs are checked. A file that is
    # still a full deck there (it carries its own .stage layout) is reported and skipped, not failed.
    def is_stub(name):
        f = os.path.join(OLD, name.split('#')[0].split('?')[0])
        return os.path.isfile(f) and 'class="stage"' not in open(f, encoding='utf-8', errors='ignore').read()
    full = sorted({o.split('#')[0].split('?')[0] for o, _ in stubs if not is_stub(o)})
    if full: print('  · not stubs yet in crowd-warmup, skipped:', ', '.join(full))
    stubs = [(o, w) for o, w in stubs if is_stub(o)]
    for old, want in stubs:
        pg = ctx.new_page(); pg.goto(GH + 'crowd-warmup/' + old); pg.wait_for_timeout(500)
        got = pg.url.split('crowd-work/', 1)[-1]
        if '?room=' in old:
            i = pg.evaluate('CWLIVE.info()')
            if i['room'] != 'pac' or i['teams']: bad(f'stub {old}: query room lost ({got}, {i})')
        elif got != want: bad(f'stub {old} -> {got}, wanted {want}')
        pg.close()
    ok('stubs forward with hash/query, old pairings land in their rooms')

    # ===== 7. cross-repo room carry + same-place rule (real partitioning) =====
    print('7 · room carry')
    ctx = context(br, viewport={'width': 1280, 'height': 720})
    a = ctx.new_page(); a.goto(GH + 'crowd-work/movies-in-theaters.html#room=glycemic'); a.wait_for_timeout(300)
    a.keyboard.press('p'); a.wait_for_timeout(500); code = a.inner_text('.jcode')
    b = ctx.new_page(); b.goto(GH + 'crowd-warmup/glycemic.html#targets'); b.wait_for_timeout(500)
    if code not in b.inner_text('.livepill'): bad(f'full screen: glycemic deck did not pick up room {code}')
    c = ctx.new_page(); c.goto(GH + 'crowd-work/new-hire-warmup.html#room=pco'); c.wait_for_timeout(300)
    c.keyboard.press('p'); c.wait_for_timeout(500); pco = c.inner_text('.jcode')
    d = ctx.new_page(); d.goto(GH + 'crowd-warmup/crowd-warmup.html#equipment'); d.wait_for_timeout(500)
    if pco not in d.inner_text('.livepill'): bad(f'full screen: PCO deck did not pick up room {pco}')
    ok('full screen: warm-up room carries into glycemic and PCO decks in the old repo')
    # Genially: hub-run warm-up (top level) does NOT carry into an embed. This is the reason for the same-place rule.
    from urllib.parse import quote
    g = ctx.new_page(); g.goto(GEN + 'deck?src=' + quote(GH + 'crowd-warmup/glycemic.html#targets')); g.wait_for_timeout(800)
    pill = g.frame_locator('#f').locator('.livepill')
    if pill.is_visible() and code in pill.inner_text(): bad('partitioning not reproduced: embed saw the top-level room')
    else: ok('confirmed: a top-level room is NOT visible inside a Genially embed (same-place rule needed)')
    # same place: warm-up embedded in Genially, then the deck embedded in the same Genially -> same room
    g2 = ctx.new_page(); g2.goto(GEN + 'deck?src=' + quote(GH + 'crowd-work/movies-in-theaters.html#room=glycemic')); g2.wait_for_timeout(800)
    f2 = g2.frame_locator('#f'); f2.locator('.pbtn').click(); g2.wait_for_timeout(600)
    ecode = f2.locator('.jcode').inner_text()
    g3 = ctx.new_page(); g3.goto(GEN + 'deck?src=' + quote(GH + 'crowd-warmup/glycemic.html#targets')); g3.wait_for_timeout(800)
    f3 = g3.frame_locator('#f')
    if ecode not in f3.locator('.livepill').inner_text(): bad(f'Genially same-place: glycemic embed did not pick up {ecode}')
    else: ok(f'Genially same-place: embedded warm-up room {ecode} carries into the embedded glycemic deck')
    g3.screenshot(path=f'{OUT}/G_genially_same_place.png')
    ctx.close()

    # ===== 8. regression: old decks untouched =====
    print('8 · regression')
    ctx = context(br, viewport={'width': 1280, 'height': 720})
    for f, teams in (('crowd-warmup.html#warmup', True), ('crowd-warmup.html#all', True), ('glycemic.html', False), ('pac.html', False)):
        pg = ctx.new_page(); e = []; errs(pg, e); pg.goto(GH + 'crowd-warmup/' + f); pg.wait_for_timeout(500)
        if not pg.inner_text('.card').strip(): bad('regression: empty card in ' + f)
        if pg.is_visible('.bbtn') != teams: bad(f'regression: teams button wrong in {f}')
        if e: bad(f'regression errors in {f}: {e[:2]}')
        pg.close()
    ctx.close(); ok('PCO (teams, shared room), NO1, PAC decks load as before')
    br.close()

print('\n' + ('ALL CLEAR' if not problems else f'{len(problems)} PROBLEM(S):\n  - ' + '\n  - '.join(problems)))
sys.exit(1 if problems else 0)
