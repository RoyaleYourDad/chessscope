# ChessScope

**Deep Chess.com analysis & player-profiling lab.** Loads every public game from a Chess.com account, replays each position through a local Stockfish engine with a two-pass search, and turns every move into a coach-grade profile: 15 skill scores, tactics & error motifs, opening repertoire, endgames & conversion, time management, mindset, playstyle, training plan, puzzles made from your own blunders, and a full markdown report.

Everything runs **locally**. Only public Chess.com API data is fetched; no game data is uploaded anywhere.

---

## Quick start

Requirements: Python 3.11+ (tested on 3.14) and the `chess` library (python-chess 2.x).

```powershell
pip install -r requirements.txt
python -m chessprof serve
```

or simply double-click **`run.bat`** on Windows. The app opens at **http://127.0.0.1:8765**.

1. Type a Chess.com username on the start screen.
2. Choose time controls / colour / max recent games (pre-filled with **50** — leave empty to analyze all matching games) and an analysis depth preset. Open **Advanced mode** for a date range, time controls, colour, rated-only and a re-analyze option. A live **fetch plan** shows how many monthly archives are already cached, which ones will be downloaded and when the scan will stop.
3. Click **Analyze games →**. Progress, ETA and logs are shown live; you can close the tab and come back (the job keeps running on the local server).
4. When it finishes, the full profile opens automatically.

The first analysis downloads Stockfish 19 once into `engine/` (about 80 MB, only if no engine is present). The bundled `engine/` folder in this project already contains it.

### Large accounts: newest-first fetching & Advanced mode

Chess.com publishes one monthly archive at a time. ChessScope walks those archives **newest-first** and downloads only the months needed to satisfy the selection:

- **Last 50 games on a 10,000-game account** downloads just the newest month or two (not the 120+ archive files of full history). The scan stops as soon as enough matching games are found, and the progress header reports how many monthly archives were checked/downloaded.
- **Scope preview before you run** (`POST /api/fetch/preview`): the start screen and the New analysis modal ask the server what a selection would do — total archives, selected window, months already cached, months to download and whether the scan stops early. Only the player profile and archive listing are requested from Chess.com; no archive is downloaded.
- **Advanced mode** gives precise control: start/end dates (UTC, inclusive, independently of the preset periods), time controls (bullet/blitz/rapid/daily), colour, rated only, max recent games (or all), and **re-analyze games even if already analyzed**. Starting an analysis also mirrors this scope into the profile filter bar so the profile reflects what you asked to analyze.
- **Cached months are reused** across selections. Expanding the scope later (e.g. from 50 to 200 games, or a date window) only downloads the additional monthly archives; already-ingested months are merged, not re-downloaded. The current month's archive is refreshed at most every 10 minutes to pick up new games.
- **Partial history is shown honestly**: the scope header and report state `partial history · N/M months cached` whenever only the archives needed for your selections are local. Nothing pretends the full account history was downloaded. If more matching games are already cached than were analyzed (e.g. the newest month held 11 matching games and you asked for 5), a banner offers **Analyze remaining** — that keeps the same scope and analyzes the cached games without extra downloads.
- Fetching **full history** (no date range and no game limit) still works archive by archive, newest-first, and resumes where it left off if interrupted.

### Analyze a single PGN (one-off)

Have a PGN file or a pasted game you want reviewed without fetching a Chess.com profile? Click **Analyze a PGN** in the sidebar (or on the start screen), then:

1. Upload a `.pgn` file or paste/type the PGN text. Headers are optional — moves alone work; `[White]` / `[Black]` names, ratings, result, opening, time control, date and `%clk` clock annotations are read when present.
2. Pick which side to analyse (**White** or **Black** — click the player card). That side becomes "you": accuracy, labels, win-probability graph and error jumps follow them, and the review board opens with them at the bottom (Black at the bottom = flipped board).
3. Choose a preset (Quick / Standard / Deep / Extreme) and click **Analyze this game**. Progress is shown live with pass 1 / pass 2 counters and can be cancelled or continued in the background.

When it finishes, the regular game viewer opens with every feature (eval bar, win-probability graph, move list, annotations, best-move arrows, phase stats, error jump, FEN / PGN export). One-off PGNs are **standalone**: they are never added to Chess.com history, profile caches, jobs, games lists, clone or reports — results live only under `data/custom/` (kept for 7 days, max 30 files) and the last review is linked on the start screen. Validation errors (empty input, more than one game, non-standard variant, illegal/malformed moves, no moves, > 600 plies or > 1.5 MB) are reported inline before anything runs. Only one analysis job (profile or PGN) runs at a time.

### Analysis presets

| Preset | Pass 1 (every position) | Pass 2 (critical positions) | Notes |
|---|---|---|---|
| Quick | depth 8, MultiPV 2 | depth 12, MultiPV 3 | fastest first look |
| Standard | depth 10, MultiPV 2 | depth 14, MultiPV 3 | balanced |
| Deep | depth 12, MultiPV 2 | depth 16, MultiPV 3 | recommended for serious profiling |
| Extreme | depth 14, MultiPV 3 | depth 19, MultiPV 3 | slowest, maximum verification |

A game is cached per preset signature, so switching presets or re-running is resumable: already analyzed games are skipped unless **Refresh** is used.

---

## The web app

- **Overview** – executive summary, grade / ChessScope Index, radar, key numbers, trends, recent games, top priorities.
- **Skills** – 15 rubric-based skills with grade, confidence, evidence games and drills.
- **Openings** – families, results, opening accuracy, eval after the opening, leaks, first-move/reply breakdowns.
- **Tactics & Errors** – move-quality donut, accuracy by phase/time/state, recurring error themes, blunder gallery (mini-boards), brilliant/great finds.
- **Endgames & Conversion** – accuracy by game state, endgame types, winning-position conversion, blown wins, comebacks, saved draws.
- **Time & Mindset** – clock usage, time trouble, instant-move rate, flag-risk games, accuracy by time spent, per-phase think time, tilt/streaks/session heatmaps.
- **Playstyle** – archetype, radar of 13 dimensions, style cards.
- **Games** – filterable game list with accuracy, ACPL, error counts, result badges; click any row to open the **game viewer** (fixed-layout board with eval bar, win-probability graph, move list, and a Chess.com-style annotation panel for every move: quality badge, best-move arrow, verdict, eval / win-probability swing, engine best, refutation, motifs and principal variation).
- **Puzzles** – interactive "find the best move" positions taken from your own blunders/mistakes/misses.
- **Analyze a PGN (one-off)** – sidebar button / start-screen card for uploading or pasting one PGN, choosing the analysed side and preset, then reviewing it in the game viewer with the chosen side at the bottom (see above).
- **Play** – two local modes on one board:
  - **Local Human vs Human** – pass-and-play for two people with **live Stockfish review after every move** (`POST /api/live/analyze`): verdict badge on the destination square, eval bar, best-move arrow, accuracy / centipawn loss / win-probability swing, engine best move, opponent refutation, engine lines, both players' running accuracy and label counts, a clickable win-probability graph and a labelled move list. Supports click-to-move **and** drag-and-drop with legal-move dots, undo, resign, flip, auto-flip, PGN/FEN export, live-analysis toggle and depth selector, and position review (`←`/`→`, `Home`/`End`, `F` flip, `U` undo, `Esc` return to live / cancel promotion). Live analysis runs when the app is served by `run.bat`; in the offline demo the board is still fully playable and the panel explains how to enable Stockfish. Moves are applied instantly and analysed asynchronously (depth 6–18, default 12, reusing the shared Stockfish handle).
  - **Play the clone** – a behavioral replica of the player, not an Elo-limited engine. It samples a move-quality class from their measured per-phase / per-state / per-clock error distribution, replays their actual repertoire (exact position, move-sequence prefix and pawn-structure fallbacks, recency-weighted), applies their measured punish / missed-win / conversion / save gates, biases moves toward their style mix, motif failures and positional tolerances, and simulates their clock from their think-time distribution and flag rate. Every move explains which profile rates produced it; a live fidelity meter and `python scripts/qa_clone.py --user <name>` verify the match numerically.
- **Full Report** – the complete markdown report rendered in-app, with download.

Global filters (time control, colour, period, rated only) re-scope the whole profile instantly from cached analyses on demand; they only cover monthly archives that are actually cached (the scope header shows `partial history · N/M months cached` until full history is fetched).

### Game viewer

Open any analysed game from **Games** (or click a brilliant/great move in **Tactics & Errors**) to jump straight to that move.

- **Paused by default** – opening a game never starts autoplay. Use the **▶ Play / ⏸ Pause** button (or `Space`) to start and stop playback at any time; stepping, flipping, clicking the graph or closing the viewer always stops the timer.
- **Stable layout** – the viewer card is a fixed-height panel on desktop. The board, eval bar, graph, controls and annotation panel keep the same size and position on every move; only the board pieces and annotations update in place. Move list and annotation text scroll inside their own panels.
- **Per-move annotations** – every move shows a quality badge on its destination square, a green arrow for the engine's best move whenever a better move existed, coloured SAN + grade symbol in the move list, and a detail panel with: verdict in plain English, eval before → after, win-probability change, accuracy and centipawn loss, engine best (SAN and from→to), opponent refutation, phase, clock / think time / material when recorded, motifs and themes, plus the engine's best line and the continuation after the played move (SAN).
- **Orientation-aware eval bar & graph** – the board opens with your colour at the bottom. The eval bar is anchored to whoever is at the bottom: the filled portion rises from the bottom in that side's colour (light for White, dark for Black) and equals their win probability, and the number under it is that player's evaluation. When you play Black the bar shows Black's share from the bottom with a negative number (e.g. `-8.08` = you are 8.08 pawns down), and it mirrors again when you flip the board with `F`. The win-probability graph is from your perspective.
- **Keyboard** – `←` / `→` previous / next move, `Home` / `End` start / end, `Space` play / pause, `F` flip board, `Esc` close.

### Boards

All boards (game viewer, puzzles, blunder gallery) use real vector pieces (`web/pieces/*.svg`, the Cburnett set from lichess-org/lila, CC BY-SA 3.0) on a strict 8×8 grid with `minmax(0, 1fr)` rows/columns, so squares are always perfect squares at any size.

Board motion lives in a small standalone module (`web/boardfx.js` + `web/boardfx.css`, exposed as `window.BoardFX`): quiet moves slide, captures fade out, castling animates the rook alongside the king, en passant fades the captured pawn and promotion reveals the new piece; drag-and-drop (pointer events, floating ghost, legal-target dots, hover highlight, click suppression) works on the play board and puzzles while click-to-move keeps working. Animations respect `prefers-reduced-motion` and never delay or block game state.

---

## CLI

```powershell
python -m chessprof analyze <user> --preset deep          # fetch in scope + analyze + build profile & report
python -m chessprof analyze <user> --preset standard --max-games 50 --workers 6
python -m chessprof analyze <user> --preset quick --since 2026-01-01 --until 2026-03-31 --time-class blitz --color white
python -m chessprof preview <user> --max-games 50          # show which monthly archives would be needed (downloads none)
python -m chessprof profile <user> --format md --out reports/me.md
python -m chessprof fetch <user>                           # only fetch/cache games (full history unless limited)
python -m chessprof fetch <user> --last-days 90 --max-games 100
python -m chessprof status <user>                          # cached games / analyses / presets
python -m chessprof doctor                                 # environment and engine check
python -m chessprof serve --port 8765 --no-open
```

`analyze` accepts selection options `--max-games N --since YYYY-MM-DD --until YYYY-MM-DD --last-days N --time-class bullet,rapid --color white|black --rated-only` plus `--refresh` (re-analyze cached games); `fetch` and `preview` accept the same selection options (without `--refresh`). `profile` accepts the filter options. Without a date range or `--max-games`, `analyze`/`fetch` cover full history; with `--max-games` only the newest monthly archives needed are downloaded.

Outputs are written to `reports/<user>_report.md` and `reports/<user>_profile.json`.

---

## How the profile is computed

- **Two-pass Stockfish**: every legal position is evaluated (MultiPV 2); positions that look critical after pass 1 — large win-probability drops, sharp unique best moves, material concessions — are re-searched deeper with 3 lines. Terminal positions are handled without the engine.
- **Move classification** (win-probability drop, mover POV): brilliant (sound sacrifice that is the best move), great (best move with a clear gap to the second line), best, excellent, good, inaccuracy (≥ 0.8%), mistake (≥ 12%), miss (missed mate or win thrown away), blunder (≥ 20%).
- **Accuracy**: Lichess-style `103.1668 * exp(-0.04354 * drop) - 3.1669`, averaged per side; ACPL is the average centipawn loss.
- **Motifs**: checks, captures, forks, pins, discovered attacks, hanging/loose pieces, back-rank threats, missed mates, material gain/loss via static exchange evaluation (SEE) and refutation lines. Each error gets themes such as *Left a piece hanging*, *Allowed a fork*, *Missed hanging piece*, *Lost material*.
- **Features**: game phase, pawn structure (doubled/isolated/passed/connected), king safety, mobility, centre control, piece activity, castling status, loose pieces, clock/time-trouble state — computed for every position.
- **Aggregations**: quality by phase / game state / move-number bucket / time spent, openings (families, variations, leaks with shrinkage for small samples), endgames (by type, move number, close vs decisive games), conversion & resilience, time management & flag risk, tilt / streaks / sessions / weekday-hour heatmap / rating progression, trends, and a playstyle archetype.
- **Skills & plan**: 15 skills scored 0–100 from the above with confidence and evidence; weakest areas drive a prioritised 7-day training plan and drills.
- **Comparison**: when no filters are applied, the profile also includes unfiltered baseline figures (`?compare=1` in the API).

---

## Project layout

```
chessprof/            Python package
  config.py           paths, presets, engine discovery/download
  fetch.py            lazy newest-first Chess.com archive fetch, scope preview, per-month cache + metrics
  custom.py           one-off PGN parsing/validation + ephemeral result storage
  metrics.py          win probability, accuracy, move labels, summaries
  motifs.py           SEE, tactical motif detection, descriptions, PV helpers
  features.py         position features (pawn structure, king safety, ...)
  analysis.py         Stockfish two-pass engine, worker pool, cache
  filters.py          period / time-class / colour / rated filters
  profile.py          all aggregations -> profile dict
  skills.py           15-skill rubric, playstyle, narrative, training plan
  report.py           markdown report generator
  server.py           local HTTP server + JSON API + job manager
  cli.py              command line interface
web/                  front-end (vanilla JS/CSS, no build step)
  index.html, styles.css, app.js, pieces/*.svg
data/                 local cache (games, raw API payloads, analyses, jobs, one-off PGN results in custom/)
reports/              generated reports and profile JSON
engine/               Stockfish binaries (auto-downloaded when missing)
scripts/              dev helpers (benchmark, QA)
```

### Data & privacy

`data/` and `reports/` are plain files on your machine. Delete their contents at any time to start from a blank slate — the app will show the start screen again with no remembered player.

---

## Notes

- Tested with Python 3.14 on Windows 11 and Chrome/Edge. The UI is responsive (desktop, tablet and mobile widths).
- The web app only listens on `127.0.0.1` by default.
- `scripts/bench_analysis.py --user <name>` is a small helper for benchmarking a preset on a subset of games; `scripts/qa_board.py` checks board geometry in a headless browser (requires `playwright`).
