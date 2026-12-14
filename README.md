# Crowd work

Warm-ups for live sessions (polls, emoji decodes, hands-up humor), a facilitator hub to pick one, and the **one canonical live layer** (`live.js`, `join.html`, `vendor/qrcode.js`) that every deck uses for phone voting.

Hub: `https://scottbrickner.github.io/crowd-work/`

## Running a warm-up

1. Open the hub. **Room:** leave it on *Standalone* unless the warm-up leads into a session.
2. Pick a warm-up, then press **Run** (to run it full screen) or **Copy link** (to embed it in Genially).
3. In the warm-up, use these keys:

| Key | Does |
|---|---|
| P | Phones (QR code) |
| N | Notes. Press again for the answer, and a third time to close. **Pop out ↗** opens them in their own window. |
| F | Full screen |
| M | Question menu |
| Space | Reveal |
| S | Score |

**The same-place rule.** A warm-up and the session it leads into must run in the same place: both full screen in the browser, or both inside the same Genially. Browsers keep an embed's storage separate from the same page opened directly. So a room opened full screen can't be seen from inside Genially, and phones would have to scan a new code.

## Room settings (hash grammar)

`file.html#[part]&room=…&teams=…`. The hash wins over `?room=` (old links still work).

| `room=` | Room | Teams |
|---|---|---|
| none, or omitted | standalone (`cw_host_solo`) | off |
| pco | the original PCO room (`cw_host`) | on |
| glycemic, pac, or any name | that session's room (`cw_host_<name>`) | off |

`teams=on` / `teams=off` overrides the teams column. `len=5` plays the 5-minute cut. Parts still work: `#warmup&room=pco`.

## Decks in another repo

Load the live layer from here; never copy it:

```html
<script>window.CW_JOIN = 'https://scottbrickner.github.io/crowd-work/join.html'</script>
<script src="https://scottbrickner.github.io/crowd-work/vendor/qrcode.js"></script>
<script src="https://scottbrickner.github.io/crowd-work/live.js?v=4"></script>
```

Bump `?v=` (and `LIVE_V` in `tools/make_warmup.py`) on every `live.js` change.

## Adding or refreshing a warm-up

1. Copy a file in `tools/warmups/` and edit the JSON: slides, `theme`, and `meta`. The `meta` fields are:
   - `cat`: popculture, icebreaker, handsup, trivia, teambattle or bridge
   - `needsPhones`
   - `refreshed`: YYYY-MM-DD
   - `evergreen`
   - `howTo`: one line
   - `blurb`
2. Run `python3 tools/make_warmup.py`. This rebuilds every warm-up and the hub's catalog. **Never hand-edit the generated `.html` files**; edit the JSON or `tools/warmup-shell.html`.
3. Mark the 5-minute cut: add `"short": true` to 5–8 slides, always including the first. The 10-minute version plays every slide (at least 10). The hub's *Time you have* step, or `&len=5` in a link, picks the cut.
4. Optionally add a facilitator line to any slide with `"n": "…"`. Otherwise the notes use a default for the slide type.
5. Pop-culture cards turn amber on the hub 60 days after `refreshed`.

### Publish checklist (for submitted warm-ups)

- [ ] Passes the "could this exclude anyone?" test: age, culture, language, shift and role
- [ ] Titles and facts only: no lyrics, posters, stills or copyrighted images
- [ ] Both cuts are honest: read the 5-minute and 10-minute versions out loud with a timer
- [ ] Works with hands up when phones are slow (`needsPhones: false`), or the tag says otherwise
- [ ] Results are room-level only; no call-outs of a person or team
- [ ] Mock data only; no patient identifiers
- [ ] `make_warmup.py` run, tests pass

## Testing before any push

```
PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers python3 tools/test_crowd.py <crowd-work> <crowd-warmup> <out-dir>
```

The test serves both repos under the real `scottbrickner.github.io` origin and a fake Genially page, with Chrome's storage partitioning switched back on (Playwright turns it off by default). It covers:

- layout at 1×, 1.25×, 1.5× and 2×
- the hub
- notes and pop-out
- hash rooms
- `CW_JOIN`
- a three-phone vote round trip (mocked `cw_*` RPCs, `_t` stamped)
- redirect stubs
- room carry between repos
- the same-place rule in Genially
- PCO, NO1 and PAC regression

Work on a branch. `main` moves only with Scott's OK, then one real phone on hospital Wi-Fi.

## Not in v1 (planned v2)

- Hands-up mode with tap-in counts
- A submission path for other educators
- Room-level counts in Supabase
- A one-page quick start
- The first bridge warm-ups
