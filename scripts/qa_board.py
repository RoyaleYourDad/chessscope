"""Quick QA: blank landing + board geometry check (Playwright + local Chrome)."""
import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
SHOTS = Path("reports/shots")
SHOTS.mkdir(parents=True, exist_ok=True)
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"

MEASURE = """() => Array.from(document.querySelectorAll('.board')).map(b => {
  const r = b.getBoundingClientRect();
  const sqs = Array.from(b.querySelectorAll('.sq')).map(s => s.getBoundingClientRect());
  const ws = sqs.map(s => s.width), hs = sqs.map(s => s.height);
  const imgs = Array.from(b.querySelectorAll('img.piece'));
  const loaded = imgs.filter(i => i.complete && i.naturalWidth > 0).length;
  return { w: +r.width.toFixed(1), h: +r.height.toFixed(1),
           sqW: [Math.min(...ws).toFixed(2), Math.max(...ws).toFixed(2)],
           sqH: [Math.min(...hs).toFixed(2), Math.max(...hs).toFixed(2)],
           rows: new Set(sqs.map(s => Math.round(s.top))).size,
           cols: new Set(sqs.map(s => Math.round(s.left))).size,
           imgs: imgs.length, loaded };
})"""

INJECT = """(w) => {
  let host = document.getElementById('boardTest');
  if (!host) { host = document.createElement('div'); host.id = 'boardTest'; document.body.appendChild(host); }
  host.style.cssText = 'position:fixed;left:16px;top:16px;z-index:99999;background:#0b1224;padding:14px;border-radius:12px;display:flex;gap:14px;align-items:flex-start;';
  const fens = ['r1bqk2r/pppp1ppp/2n2n2/2b1p3/2B1P3/2N2N2/PPPP1PPP/R1BQK2R w KQkq - 4 4',
                'r2q1rk1/ppp2ppp/2npbn2/8/2B1P3/2N2N2/PPP2PPP/R1BQ1RK1 b - - 0 9'];
  host.innerHTML = fens.map((fen, i) => '<div style="width:' + w + 'px">' +
      renderBoard(fen, { coords: true, orientation: i === 0 ? 'white' : 'black' }) +
      renderBoard(fen, { coords: true, orientation: 'white', highlights: { e4: 'sel', d4: 'hint', f3: 'good', c6: 'bad' }, lastMove: ['e2', 'e4'] }) + '</div>').join('');
}"""


def main():
    errs = []
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROME, headless=True, args=["--no-sandbox", "--disable-gpu"])
        pg = browser.new_context(viewport={"width": 1440, "height": 1000}).new_page()
        pg.on("pageerror", lambda e: errs.append(f"pageerror: {e}"))
        pg.on("console", lambda m: errs.append(f"console: {m.text}") if m.type == "error" else None)
        pg.on("response", lambda r: errs.append(f"HTTP {r.status} {r.url}") if r.status >= 400 else None)
        pg.goto("http://127.0.0.1:8765/", wait_until="domcontentloaded")
        pg.wait_for_selector(".landing-title", timeout=20000)
        pg.wait_for_timeout(700)
        print("landing:", pg.locator(".landing-title").inner_text(),
              "| input value:", repr(pg.locator("#setupUser").input_value()),
              "| placeholder:", pg.locator("#setupUser").get_attribute("placeholder"))
        print("users API:", pg.evaluate("fetch('/api/users').then(r => r.text())"))
        print("user chip:", pg.locator("#userChip").inner_text().replace("\n", " | ")[:80] if pg.locator("#userChip").count() else "(none)")
        pg.screenshot(path=str(SHOTS / "qa_landing_blank.png"), full_page=True)

        for width in (520, 300, 230):
            pg.evaluate(INJECT, width)
            pg.wait_for_timeout(400)
            res = pg.evaluate(MEASURE)
            print(f"boards @ {width}px:")
            for r in res:
                print("   ", json.dumps(r))
            if width in (520, 230):
                pg.locator("#boardTest .board").first.screenshot(path=str(SHOTS / f"qa_board_{width}_white.png"))
                pg.locator("#boardTest .board").nth(1).screenshot(path=str(SHOTS / f"qa_board_{width}_black.png"))
                pg.locator("#boardTest .board").nth(3).screenshot(path=str(SHOTS / f"qa_board_{width}_hl.png"))
        browser.close()
    print("errors:", errs[:10])


if __name__ == "__main__":
    main()
