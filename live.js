/* Crowd work: live phone voting (host side). Canonical copy: scottbrickner/crowd-work.
   Backend: Supabase cw_* RPCs (security definer, host_key gated).
   v4 (2026-12): window.CW_JOIN override; room/teams from the hash as well as the query. Defaults unchanged. */
(function () {
  var SB = 'https://ixzjhchfgicxgaqhmkku.supabase.co/rest/v1/rpc/';
  var KEY = 'sb_publishable_5MEQDil_WX4DGO0SHK099w_mSYoOMYA';
  /* Decks hosted in another repo set window.CW_JOIN to this repo's join.html. Default: join.html next to the deck. */
  var JOIN = window.CW_JOIN || location.href.replace(/[?#].*$/, '').replace(/[^/]*$/, '') + 'join.html';
  var D = window.DECK, API = window.DECKAPI;
  var $ = function (s) { return document.querySelector(s); };
  /* Teams are per deck: DECK.teams = [{e,n,c}] (max 4), or false for no teams. Omitted = the original emergency-response teams. */
  var DEF_TEAMS = [{ e: '💙', n: 'Team “Not Today”', c: '#5aa9ff' }, { e: '⚡', n: 'Zoll Patrol', c: '#ffcc4d' }, { e: '🧠', n: 'CVA Commandos', c: '#c58cff' }, { e: '🏥', n: 'Not-the-ER Team', c: '#4ade80' }];
  /* URL overrides so a warm-up can ride along in a session's room. The hash wins over the query
     (Genially keeps the hash): movies-in-theaters.html#room=glycemic  ·  crowd-warmup.html#warmup&room=pco
     room=pco   -> the original shared PCO room (key cw_host) with PCO teams
     room=none  -> the standalone room, no teams
     room=other -> that session's room, no teams (add teams=on to turn them on) */
  function kv(str, sep, out) { str.split(sep).forEach(function (t) { var p = t.split('='); if (p.length > 1 && p[0]) out[decodeURIComponent(p[0]).toLowerCase()] = decodeURIComponent(p[1] || ''); }); return out; }
  var QS = kv((location.search || '').replace(/^\?/, ''), '&', {});
  var HS = kv((location.hash || '').replace(/^#/, ''), '&', {});
  var R = (HS.room || QS.room || '').toLowerCase(), TM = (HS.teams || QS.teams || '').toLowerCase();
  if (R && /^[a-z0-9_-]{1,32}$/.test(R)) {
    if (R === 'pco') { delete D.room; if (D.teams === false) D.teams = undefined; }
    else { D.room = R === 'none' ? 'solo' : R; D.teams = false; }
  }
  if (TM === 'off') D.teams = false; else if (TM === 'on' && D.teams === false) D.teams = undefined;
  var NOTEAMS = D.teams === false;
  var TEAMS = NOTEAMS ? [] : (Array.isArray(D.teams) && D.teams.length ? D.teams.slice(0, 4) : DEF_TEAMS);
  /* Host room memory is per room group: DECK.room. Omitted = 'cw_host' (shared by the original four decks, so one room carries across them). */
  var ROOMKEY = D.room ? 'cw_host_' + D.room : 'cw_host';
  var scores = null, scoreBusy = false;
  var room = null, curQ = '', lastSent = '', visible = true, cmpCounts = null, cmpKey = '', counts = null, pollT = null, busy = false;

  function rpc(fn, body) {
    return fetch(SB + fn, { method: 'POST', headers: { apikey: KEY, 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
      .then(function (r) {
        if (!r.ok) return r.text().then(function (t) { var m = t; try { m = JSON.parse(t).message || t; } catch (e) {} throw new Error(m); });
        return r.status === 204 ? null : r.text().then(function (t) { return t ? JSON.parse(t) : null; });
      });
  }
  function save() { try { room ? localStorage.setItem(ROOMKEY, JSON.stringify(room)) : localStorage.removeItem(ROOMKEY); } catch (e) {} }
  function load() {
    try { var r = JSON.parse(localStorage.getItem(ROOMKEY) || 'null'); if (r && Date.now() - r.at < 4 * 3600e3) return r; } catch (e) {}
    return null;
  }
  function hostKey() {
    var a = new Uint8Array(18);
    (window.crypto || window.msCrypto).getRandomValues(a);
    return Array.prototype.map.call(a, function (b) { return ('0' + b.toString(16)).slice(-2); }).join('');
  }
  function isVote(s) { return s.t === 'trivia' || !!s.v; }
  var REVEAL = 1;

  function stateFor() {
    var g = API.get(), s = g.s, base = { deck: D.id, kick: D.kick, acc: D.acc, i: g.i, e: s.e, teams: NOTEAMS ? 0 : (D.teams ? TEAMS : null) };
    if (isVote(s)) {
      var rv = !s.hold && g.st >= REVEAL;
      var opts = s.o.map(function (o) { return s.t === 'trivia' ? o[1] : o[0] + '  ' + o[1]; }), n = opts.length;
      /* Confidence tap: choice = answer + n * c, c: 0 sure, 1 guessing, 2 not rated. opts is sent 3x so cw_vote's range check passes. */
      if (s.conf) opts = opts.concat(opts, opts);
      return Object.assign(base, {
        kind: 'vote', qkey: D.id + ':' + s.k, q: s.q,
        opts: opts, nopt: n, conf: !!s.conf, hold: !!s.hold, letters: s.t === 'trivia',
        open: !rv, reveal: rv, answer: s.t === 'trivia' && !s.hold ? s.a : null, big: !!s.big
      });
    }
    if (s.t === 'score') return Object.assign(base, { kind: 'score', q: s.h });
    if (s.t === 'title') return Object.assign(base, { kind: 'title', q: s.h });
    return Object.assign(base, { kind: 'hands', q: (s.q || s.h || '').replace(/<[^>]+>/g, '') });
  }

  function sync() {
    if (API.get().s.t === 'score') renderBoards();
    if (!room || !visible) { return; }
    var st = stateFor(), js = JSON.stringify(st);
    if (js !== lastSent) {
      lastSent = js;
      rpc('cw_set_state', { p_code: room.code, p_host_key: room.key, p_state: st }).then(function () { setStatus(''); })
        .catch(function (e) { lastSent = ''; setStatus(/not host/.test(e.message) ? 'Room expired — start a new one' : 'Offline — retrying…'); });
    }
    var qk = D.id + ':' + API.get().s.k;
    if (qk !== curQ) { curQ = qk; counts = null; setVotes(isVote(API.get().s) ? 0 : null); }
    paintBars();
  }

  function pollCounts() {
    clearTimeout(pollT);
    pollT = setTimeout(pollCounts, 1500);
    if (!room || busy || !visible) return;
    var s = API.get().s;
    if (s.t === 'score' || $('.board').classList.contains('on')) fetchScores();
    if (!isVote(s)) { setVotes(null); return; }
    if (!lastSent) sync();
    busy = true;
    var qk = D.id + ':' + s.k;
    if (s.cmp && cmpKey !== s.cmp) { cmpKey = s.cmp; cmpCounts = null;
      rpc('cw_counts', { p_code: room.code, p_qkey: D.id + ':' + s.cmp }).then(function (r) { cmpCounts = norm(r, s.o.length); paintBars(); }).catch(function () { cmpKey = ''; }); }
    rpc('cw_counts', { p_code: room.code, p_qkey: qk }).then(function (r) {
      busy = false;
      if (API.get().s.k + '' !== qk.split(':').pop()) return;
      counts = norm(r || { total: 0, counts: {} }, s.o.length);
      setVotes(counts.total);
      paintBars();
    }).catch(function () { busy = false; });
  }

  /* Fold raw choice counts (answer + n * confidence) back to per-answer totals + confidence split. */
  function norm(r, n) {
    var out = { total: (r && r.total) || 0, counts: {}, conf: {} };
    if (!r || !r.counts) return out;
    Object.keys(r.counts).forEach(function (c) {
      var v = r.counts[c], k = (+c) % n, cf = Math.floor(+c / n);
      out.counts[k] = (out.counts[k] || 0) + v;
      out.conf[k] = out.conf[k] || [0, 0, 0];
      if (cf >= 0 && cf <= 2) out.conf[k][cf] += v;
    });
    return out;
  }
  function setVotes(n) {
    var el = $('.votes');
    if (!el) return;
    if (n == null) { el.style.display = 'none'; return; }
    el.style.display = '';
    el.textContent = '📱 ' + n + (n === 1 ? ' vote' : ' votes');
  }
  function setStatus(t) { var el = $('.livestat'); if (el) el.textContent = t; }

  function paintBars() {
    var g = API.get(), tiles = document.querySelectorAll('.card .tile');
    var show = room && isVote(g.s) && g.st >= REVEAL && counts && counts.total > 0;
    tiles.forEach(function (t, k) {
      var f = t.querySelector('.fill'), p = t.querySelector('.pct');
      if (!show) { if (f) f.remove(); if (p) p.remove(); return; }
      var n = (counts.counts && counts.counts[k]) || 0, pct = Math.round(n / counts.total * 100);
      if (!f) { f = document.createElement('div'); f.className = 'fill'; t.insertBefore(f, t.firstChild); }
      if (!p) { p = document.createElement('span'); p.className = 'pct'; t.appendChild(p); }
      requestAnimationFrame(function () { f.style.width = pct + '%'; });
      var was = '';
      if (g.s.cmp && cmpCounts && cmpCounts.total > 0) { was = '<small>was ' + Math.round(((cmpCounts.counts && cmpCounts.counts[k]) || 0) / cmpCounts.total * 100) + '%</small>'; }
      var cs = '';
      if (g.s.conf && counts.conf[k]) { var c3 = counts.conf[k]; cs = '<small class="csplit">' + c3[0] + ' sure · ' + c3[1] + ' guess</small>'; }
      p.innerHTML = pct + '%' + was + cs;
    });
    var cw = document.querySelector('.card .cwrong');
    if (cw) {
      if (show && g.s.conf && g.s.t === 'trivia' && !g.s.hold) {
        var bad = 0;
        Object.keys(counts.conf).forEach(function (k) { if (+k !== g.s.a) bad += counts.conf[k][0]; });
        var bp = Math.round(bad / counts.total * 100);
        cw.innerHTML = '🎯 Confidently wrong: <b>' + bp + '%</b> of the room' + (bp ? ' — that’s the one to talk about.' : ' — nice.');
        cw.style.display = '';
      } else cw.style.display = 'none';
    }
  }

  function fetchScores() {
    if (NOTEAMS) return;
    if (!room) { renderBoards(); return; }
    if (scoreBusy) return; scoreBusy = true;
    rpc('cw_scores', { p_code: room.code }).then(function (r) { scoreBusy = false; scores = r; renderBoards(); }).catch(function () { scoreBusy = false; });
  }
  function renderBoards() {
    if (NOTEAMS) { document.querySelectorAll('.bars').forEach(function (box) { box.innerHTML = '<div class="bnote">No teams today — on to the next one ▶</div>'; }); return; }
    document.querySelectorAll('.bars').forEach(function (box) {
      if (!room) { box.innerHTML = '<div class="bnote">Press <b>P</b> to open a room — phones pick a team when they join.</div>'; return; }
      if (!scores || !scores.teams) { if (!box.children.length) box.innerHTML = '<div class="bnote">Loading standings…</div>'; return; }
      var ts = scores.teams.slice().sort(function (a, b) { return b.points - a.points || b.players - a.players; });
      var maxp = Math.max(1, ts[0].points), top = ts[0].points;
      var html = ts.map(function (x, k) {
        var T = TEAMS[x.team], w = Math.round(x.points / maxp * 100);
        return '<div class="brow' + (x.points === top && top > 0 ? ' lead' : '') + '" style="--tc:' + T.c + '"><div class="bf" style="width:' + w + '%"></div>' +
          '<span class="be">' + (x.points === top && top > 0 ? '👑' : T.e) + '</span><span class="bn">' + (x.points === top && top > 0 ? T.e + ' ' : '') + T.n + '<small>' + x.players + (x.players === 1 ? ' player' : ' players') + '</small></span>' +
          '<span class="bp">' + x.points + '</span></div>';
      }).join('');
      if (!scores.rounds) html += '<div class="bnote">No points yet — scoring starts at the first trivia reveal.</div>';
      box.innerHTML = html;
    });
  }

  function showJoin(on) {
    var j = $('.join');
    if (!on) { j.classList.remove('on'); return; }
    var url = JOIN + '?c=' + room.code;
    $('.jcode').textContent = room.code;
    $('.jurl').textContent = JOIN.replace(/^https?:\/\//, '');
    try {
      var qr = qrcode(0, 'M'); qr.addData(url); qr.make();
      $('.jqr').innerHTML = qr.createSvgTag({ cellSize: 8, margin: 2, scalable: true });
    } catch (e) { $('.jqr').textContent = url; }
    j.classList.add('on');
  }

  function start(fresh) {
    if (room && !fresh) { showJoin(true); return; }
    setStatus('Starting…');
    var key = hostKey();
    rpc('cw_create_room', { p_host_key: key }).then(function (code) {
      room = { code: code, key: key, at: Date.now() }; save(); lastSent = '';
      $('.livepill').style.display = ''; $('.livepill').textContent = '📱 ' + code;
      setStatus(''); sync(); pollCounts(); showJoin(true);
    }).catch(function () {
      setStatus('');
      alert('Couldn’t reach the voting server. Check the Wi-Fi — hands-up still works fine.');
    });
  }

  function board() { if (NOTEAMS) return; var b = $('.board'); if (b.classList.toggle('on')) fetchScores(); }
  window.CWLIVE = { board: board, sync: sync, toggle: function () { $('.join').classList.contains('on') ? showJoin(false) : start(false); },
    /* Read-only helpers, added for the PAC deck's room-level tally. Older decks never call them. */
    hasRoom: function () { return !!room; },
    info: function () { return { room: D.room === 'solo' ? 'standalone' : (D.room || 'pco'), teams: !NOTEAMS, code: room ? room.code : null }; },
    counts: function (qkey) { return room ? rpc('cw_counts', { p_code: room.code, p_qkey: qkey }) : Promise.reject(new Error('no room')); } };
  $('.pbtn').onclick = window.CWLIVE.toggle;
  $('.livepill').onclick = window.CWLIVE.toggle;
  $('.jclose').onclick = function () { showJoin(false); };
  $('.jnew').onclick = function () { start(true); };
  $('.bbtn').onclick = board;
  if (NOTEAMS) $('.bbtn').style.display = 'none';
  $('.bclose').onclick = function () { $('.board').classList.remove('on'); };

  if ('IntersectionObserver' in window) {
    visible = false;
    new IntersectionObserver(function (es) {
      var v = es[es.length - 1].intersectionRatio >= 0.5;
      if (v && !visible) { visible = true; lastSent = ''; sync(); pollCounts(); } else if (!v) visible = false;
    }, { threshold: [0, 0.5, 1] }).observe(document.querySelector('.stage'));
  }
  room = load();
  if (room) { $('.livepill').style.display = ''; $('.livepill').textContent = '📱 ' + room.code; sync(); pollCounts(); }
})();
