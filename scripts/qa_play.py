"""QA: local Human vs Human play tab — moves, live analysis, drag/drop, layout.

Start a server on the target port first (python -m chessprof serve --port 8799 --no-open).
Usage: python scripts/qa_play.py [base_url] [username]
"""
import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
SHOTS = Path("reports/shots")
SHOTS.mkdir(parents=True, exist_ok=True)
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8799"
USER = sys.argv[2] if len(sys.argv) > 2 else "isaxonchess"


def sq_center(pg, sq):
    box = pg.locator(".h2h-board-card .board .sq[data-sq='%s']" % sq).bounding_box()
    return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2


def main():
    errs = []
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROME, headless=True, args=["--no-sandbox", "--disable-gpu"])
        ctx = browser.new_context(viewport={"width": 1440, "height": 1250})
        pg = ctx.new_page()
        pg.on("pageerror", lambda e: errs.append(f"pageerror: {e}"))
        pg.on("console", lambda m: errs.append(f"console: {m.text}") if m.type == "error" else None)
        pg.on("response", lambda r: errs.append(f"HTTP {r.status} {r.url}") if r.status >= 400 else None)

        pg.goto(f"{BASE}/?user={USER}&tab=play", wait_until="domcontentloaded")
        pg.wait_for_selector(".h2h-board-card .board", timeout=30000)
        pg.wait_for_timeout(500)
        print("mode buttons:", pg.locator(".play-kind-btn").count(), "| board:", pg.locator(".h2h-board-card .board").count())
        print("landing/profile title:", pg.locator(".sec-title").first.inner_text())
        pg.screenshot(path=str(SHOTS / "qa_play_initial.png"), full_page=True)

        # --- click-to-move: 1. e4, ... e5, 2. Nf3
        for a, b in (("e2", "e4"), ("e7", "e5")):
            pg.locator(f".h2h-board-card .board .sq[data-sq='{a}']").click()
            pg.wait_for_selector(".h2h-board-card .board .sq.dot, .h2h-board-card .board .sq.cap-dot", timeout=3000)
            dots = pg.locator(".h2h-board-card .board .sq.dot, .h2h-board-card .board .sq.cap-dot").count()
            print(f"select {a}: legal dots = {dots}")
            pg.locator(f".h2h-board-card .board .sq[data-sq='{b}']").click()
            pg.wait_for_timeout(80)
            pg.wait_for_timeout(2600)
        print("moves in list:", pg.locator("#h2hMoveList .mv").count())
        print("badge:", pg.locator(".live-badge").first.inner_text() if pg.locator(".live-badge").count() else "(none yet)")
        print("eval after:", pg.locator(".live-eval-after").inner_text() if pg.locator(".live-eval-after").count() else "(none)")
        print("evalbar height %:", pg.evaluate("(() => { const f = document.querySelector('.h2h-eval-col .evalbar-fill'); return f ? f.style.height : null; })()"))
        print("summary acc:", [el.inner_text().split("\n")[0] for el in pg.locator(".live-side-acc").all()])

        # --- drag-and-drop: Ng1-f3
        pg.evaluate("window.__animOverlays = 0; new MutationObserver(ms => { for (const m of ms) for (const n of m.addedNodes) if (n.nodeType===1 && n.classList && /ghost|boardfx/.test(n.className)) window.__animOverlays++; }).observe(document.body, {childList:true, subtree:true});")
        x1, y1 = sq_center(pg, "g1")
        x2, y2 = sq_center(pg, "f3")
        pg.mouse.move(x1, y1)
        pg.mouse.down()
        pg.mouse.move(x1 + 3, y1 - 3, steps=2)
        pg.mouse.move((x1 + x2) / 2, (y1 + y2) / 2, steps=6)
        drag_state = pg.evaluate("({ghost: !!document.querySelector('.boardfx-drag-ghost'), bodyDrag: document.body.classList.contains('dragging-piece'), targets: document.querySelectorAll('.sq[data-drag-target]').length, src: !!document.querySelector('.sq.drag-src')})")
        print("mid-drag:", json.dumps(drag_state))
        pg.mouse.move(x2, y2, steps=6)
        pg.mouse.up()
        pg.wait_for_timeout(2600)
        print("after drag moves:", pg.locator("#h2hMoveList .mv").count(), "| ghost leftovers:", pg.locator(".boardfx-drag-ghost, .boardfx-ghost").count(), "| overlays seen:", pg.evaluate("window.__animOverlays"))
        print("board fen-ish pieces:", pg.locator(".h2h-board-card .board .sq[data-sq='f3'] img.pc").count(), pg.locator(".h2h-board-card .board .sq[data-sq='g1'] img.pc").count())

        # --- promotion picker + review navigation + undo
        pg.locator(".h2h-board-card .viewer-controls button[title='Starting position']").click()
        pg.wait_for_timeout(200)
        print("review note:", pg.locator(".h2h-review-note").inner_text()[:70] if pg.locator(".h2h-review-note").count() else "(none)")
        pg.locator(".h2h-board-card .viewer-controls button[title='Return to the live position']").click()
        pg.wait_for_timeout(200)
        pg.screenshot(path=str(SHOTS / "qa_play_after3.png"), full_page=True)

        # --- narrow viewport overflow check
        for w in (1024, 760, 420):
            pg.set_viewport_size({"width": w, "height": 1000})
            pg.wait_for_timeout(150)
            ov = pg.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
            print(f"viewport {w}px: horizontal overflow = {ov}px")
        pg.set_viewport_size({"width": 1440, "height": 1000})

        # --- demo mode H2H still playable (analysis message, no crash)
        pg2 = ctx.new_page()
        pg2.on("pageerror", lambda e: errs.append(f"demo pageerror: {e}"))
        pg2.goto(f"{BASE}/?demo=1", wait_until="domcontentloaded")
        pg2.wait_for_selector("#view .sec-title", timeout=15000)
        pg2.wait_for_timeout(400)
        pg2.locator(".nav-item[data-tab='play']").click()
        pg2.wait_for_selector(".h2h-board-card .board", timeout=15000)
        pg2.locator(".h2h-board-card .board .sq[data-sq='d2']").click()
        pg2.locator(".h2h-board-card .board .sq[data-sq='d4']").click()
        pg2.wait_for_timeout(500)
        print("demo h2h moves:", pg2.locator("#h2hMoveList .mv").count(), "| live panel:", pg2.locator(".live-panel").inner_text().replace("\n", " ")[:130])

        browser.close()
    print("errors:", errs[:12])


if __name__ == "__main__":
    main()
