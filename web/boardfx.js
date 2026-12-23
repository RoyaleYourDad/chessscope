/* ==========================================================================
   BoardFX — standalone board movement + drag-and-drop effects.
   Public API (window.BoardFX):
     animateMove(boardEl, step, opts) -> Promise<void>
     animateSequence(boardEl, steps, opts) -> Promise<void>
     registerDrag(kind, provider)
   ========================================================================== */
(function(){
  "use strict";

  if(typeof window === "undefined" || typeof document === "undefined") return;

  const FILES = "abcdefgh";
  const MOVE_MS = 190;
  const SEQUENCE_MOVE_MS = 160;
  const MOVE_EASING = "cubic-bezier(.2,.75,.25,1)";
  const PIECE_INSET = 0.03; // .sq .pc is 94% of the square, centered
  const DRAG_THRESHOLD = 5;
  const CLICK_SUPPRESS_MS = 80;

  function noop(){}

  /* ------------------------------------------------------------------------
     Minimal standalone chess helpers
     ------------------------------------------------------------------------ */
  function isSquareName(sq){
    return typeof sq === "string" && /^[a-h][1-8]$/.test(sq);
  }

  function squareIndex(sq){
    return FILES.indexOf(sq.charAt(0)) + (sq.charCodeAt(1) - 49) * 8; // '1' -> rank 0
  }

  function squareName(idx){
    return FILES.charAt(idx & 7) + ((idx >> 3) + 1);
  }

  function parseFen(fen){
    if(typeof fen !== "string") return null;
    const parts = fen.trim().split(/\s+/);
    if(!parts[0]) return null;
    const rows = parts[0].split("/");
    if(rows.length !== 8) return null;
    const board = new Array(64).fill(null);
    for(let r=0;r<8;r++){
      let f = 0;
      for(let i=0;i<rows[r].length;i++){
        const ch = rows[r].charAt(i);
        if(ch >= "1" && ch <= "8"){
          f += ch.charCodeAt(0) - 48;
          if(f > 8) return null;
          continue;
        }
        const type = ch.toLowerCase();
        if(type.length !== 1 || "pnbrqk".indexOf(type) === -1 || f >= 8) return null;
        board[(7-r)*8+f] = { color: ch === type ? "b" : "w", type: type };
        f++;
      }
      if(f !== 8) return null;
    }
    return { board: board };
  }

  function parseUci(uci){
    if(typeof uci !== "string") return null;
    const m = /^([a-h][1-8])([a-h][1-8])[qrbn]?$/.exec(uci.trim().toLowerCase());
    if(!m) return null;
    return { from: squareIndex(m[1]), to: squareIndex(m[2]) };
  }

  function pieceSrc(piece){
    return "pieces/" + piece.color + piece.type.toUpperCase() + ".svg";
  }

  /* ------------------------------------------------------------------------
     Shared DOM helpers
     ------------------------------------------------------------------------ */
  function isElementLike(el){
    return !!(el && el.nodeType === 1 && typeof el.getBoundingClientRect === "function" && typeof el.appendChild === "function");
  }

  function closestEl(node, selector){
    let el = node;
    if(el && el.nodeType === 3) el = el.parentElement;
    if(!el || typeof el.closest !== "function") return null;
    return el.closest(selector);
  }

  function findSquare(boardEl, sq){
    if(!boardEl || !isSquareName(sq) || typeof boardEl.querySelector !== "function") return null;
    return boardEl.querySelector('.sq[data-sq="' + sq + '"]');
  }

  function prefersReducedMotion(){
    try{
      return typeof window.matchMedia === "function" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    }catch(err){
      return false;
    }
  }

  function normalizeOrientation(value){
    if(typeof value !== "string") return null;
    const v = value.toLowerCase();
    return v === "white" || v === "black" ? v : null;
  }

  function readOrientation(boardEl, fallback){
    let attr = null;
    try{ attr = boardEl && typeof boardEl.getAttribute === "function" ? boardEl.getAttribute("data-orientation") : null; }
    catch(err){ attr = null; }
    return normalizeOrientation(attr) || normalizeOrientation(fallback) || "white";
  }

  function normalizeDuration(value){
    if(value === null || value === undefined || value === "") return null;
    const n = Number(value);
    return Number.isFinite(n) && n >= 0 ? n : null;
  }

  function chooseDuration(stepDuration, optionDuration, fallback){
    const a = normalizeDuration(stepDuration);
    if(a !== null) return a;
    const b = normalizeDuration(optionDuration);
    if(b !== null) return b;
    return fallback;
  }

  /* ------------------------------------------------------------------------
     Move animation helpers
     ------------------------------------------------------------------------ */
  function getGeometry(boardEl){
    let rect;
    try{ rect = boardEl.getBoundingClientRect(); }catch(err){ return null; }
    if(!rect || !(rect.width > 0) || !(rect.height > 0)) return null;
    return { cellW: rect.width / 8, cellH: rect.height / 8 };
  }

  function pieceBox(squareIdx, orientation, cellW, cellH){
    const file = squareIdx & 7;
    const rank = squareIdx >> 3;
    const col = orientation === "black" ? 7 - file : file;
    const row = orientation === "black" ? rank : 7 - rank;
    const w = cellW * (1 - 2 * PIECE_INSET);
    const h = cellH * (1 - 2 * PIECE_INSET);
    return {
      left: col * cellW + cellW * PIECE_INSET,
      top: row * cellH + cellH * PIECE_INSET,
      width: w,
      height: h
    };
  }

  function makeOverlayPiece(src, box, zIndex){
    const img = document.createElement("img");
    img.className = "boardfx-ghost";
    img.alt = "";
    img.draggable = false;
    img.setAttribute("aria-hidden", "true");
    img.src = src;
    const st = img.style;
    st.position = "absolute";
    st.left = box.left + "px";
    st.top = box.top + "px";
    st.width = box.width + "px";
    st.height = box.height + "px";
    st.zIndex = String(zIndex);
    st.display = "block";
    st.margin = "0";
    st.padding = "0";
    st.border = "0";
    st.maxWidth = "none";
    st.maxHeight = "none";
    st.objectFit = "contain";
    st.pointerEvents = "none";
    st.userSelect = "none";
    st.transformOrigin = "50% 50%";
    st.willChange = "transform, opacity";
    st.backfaceVisibility = "hidden";
    return img;
  }

  function slideFrames(dx, dy, lift){
    return [
      { transform: "translate3d(0px, 0px, 0) scale(1)" },
      { transform: "translate3d(" + (dx * 0.5) + "px, " + (dy * 0.5) + "px, 0) scale(" + lift + ")", offset: 0.5 },
      { transform: "translate3d(" + dx + "px, " + dy + "px, 0) scale(1)" }
    ];
  }

  function captureFrames(){
    return [
      { opacity: 1, transform: "translate3d(0px, 0px, 0) scale(1)" },
      { opacity: 0.85, transform: "translate3d(0px, 0px, 0) scale(0.97)", offset: 0.35 },
      { opacity: 0, transform: "translate3d(0px, 0px, 0) scale(0.72)" }
    ];
  }

  function getRAF(){
    if(typeof window.requestAnimationFrame === "function"){
      return function(cb){ return window.requestAnimationFrame(cb); };
    }
    if(typeof requestAnimationFrame === "function"){
      return function(cb){ return requestAnimationFrame(cb); };
    }
    return null;
  }

  function cancelRAF(id){
    if(!id) return;
    if(typeof window.cancelAnimationFrame === "function") window.cancelAnimationFrame(id);
    else if(typeof cancelAnimationFrame === "function") cancelAnimationFrame(id);
    else clearTimeout(id);
  }

  /* ------------------------------------------------------------------------
     Public: animateMove / animateSequence
     ------------------------------------------------------------------------ */
  function animateMove(boardEl, step, opts){
    try{
      if(prefersReducedMotion()) return Promise.resolve();
      if(!isElementLike(boardEl) || !step || typeof step !== "object") return Promise.resolve();
      const options = opts && typeof opts === "object" ? opts : {};
      const duration = chooseDuration(step.duration, options.duration, MOVE_MS);
      if(duration === 0) return Promise.resolve();

      const before = parseFen(step.fenBefore);
      const after = parseFen(step.fenAfter);
      const move = parseUci(step.uci);
      if(!before || !after || !move || move.from === move.to) return Promise.resolve();
      const piece = before.board[move.from];
      if(!piece) return Promise.resolve();
      const geom = getGeometry(boardEl);
      if(!geom) return Promise.resolve();

      const probe = document.createElement("img");
      if(!probe || typeof probe.animate !== "function") return Promise.resolve();

      const orientation = normalizeOrientation(options.orientation) || readOrientation(boardEl, "white");
      const fromFile = move.from & 7, fromRank = move.from >> 3;
      const toFile = move.to & 7;

      // Castling: the king moves two files and the rook hops alongside it.
      let rookMove = null;
      if(piece.type === "k" && Math.abs(toFile - fromFile) === 2){
        const rFrom = fromRank * 8 + (toFile > fromFile ? 7 : 0);
        const rTo = fromRank * 8 + (toFile > fromFile ? 5 : 3);
        const rook = before.board[rFrom];
        if(rook && rook.type === "r" && rook.color === piece.color){
          rookMove = { from: rFrom, to: rTo, piece: rook };
        }
      }

      // Captured piece: destination normally, or the pawn behind the target on en passant.
      let captureAt = -1, captured = null;
      if(piece.type === "p" && fromFile !== toFile && !before.board[move.to]){
        const epIdx = fromRank * 8 + toFile;
        const ep = before.board[epIdx];
        if(ep && ep.color !== piece.color){ captureAt = epIdx; captured = ep; }
      }else{
        const victim = before.board[move.to];
        if(victim && victim.color !== piece.color){ captureAt = move.to; captured = victim; }
      }

      return new Promise(function(resolve){
        let settled = false, rafA = 0, rafB = 0;
        const nodes = [], anims = [], hidden = [], hiddenSet = new Set();

        function finish(){
          if(settled) return;
          settled = true;
          cancelRAF(rafA); cancelRAF(rafB);
          rafA = 0; rafB = 0;
          for(let i=0;i<hidden.length;i++){
            try{ hidden[i].el.style.visibility = hidden[i].previous; }catch(err){}
          }
          hidden.length = 0;
          for(let i=0;i<anims.length;i++){
            try{ anims[i].cancel(); }catch(err){}
          }
          anims.length = 0;
          for(let i=0;i<nodes.length;i++){
            try{ if(nodes[i].parentNode) nodes[i].parentNode.removeChild(nodes[i]); }catch(err){}
          }
          nodes.length = 0;
          resolve();
        }

        try{
          const fromBox = pieceBox(move.from, orientation, geom.cellW, geom.cellH);
          const toBox = pieceBox(move.to, orientation, geom.cellW, geom.cellH);
          const jobs = [];

          const hideRealPieces = function(sq){
            const sqEl = findSquare(boardEl, sq);
            if(!sqEl || typeof sqEl.querySelectorAll !== "function") return;
            const imgs = sqEl.querySelectorAll("img.pc");
            for(let i=0;i<imgs.length;i++){
              const img = imgs[i];
              if(!img || hiddenSet.has(img)) continue;
              hiddenSet.add(img);
              hidden.push({ el: img, previous: img.style.visibility });
              img.style.visibility = "hidden";
            }
          };

          // The final DOM is already on the board: hide its destination piece(s) until landing.
          hideRealPieces(squareName(move.to));
          if(rookMove) hideRealPieces(squareName(rookMove.to));

          if(captured){
            const capGhost = makeOverlayPiece(pieceSrc(captured), pieceBox(captureAt, orientation, geom.cellW, geom.cellH), 30);
            boardEl.appendChild(capGhost);
            nodes.push(capGhost);
            jobs.push({
              el: capGhost,
              frames: captureFrames(),
              timing: { duration: Math.max(1, Math.round(duration * 0.72)), easing: MOVE_EASING, fill: "both" }
            });
          }

          if(rookMove){
            const rb = pieceBox(rookMove.from, orientation, geom.cellW, geom.cellH);
            const rt = pieceBox(rookMove.to, orientation, geom.cellW, geom.cellH);
            const rookGhost = makeOverlayPiece(pieceSrc(rookMove.piece), rb, 31);
            boardEl.appendChild(rookGhost);
            nodes.push(rookGhost);
            jobs.push({
              el: rookGhost,
              frames: slideFrames(rt.left - rb.left, rt.top - rb.top, 1.035),
              timing: { duration: duration, easing: MOVE_EASING, fill: "both" }
            });
          }

          const ghost = makeOverlayPiece(pieceSrc(piece), fromBox, 32);
          boardEl.appendChild(ghost);
          nodes.push(ghost);
          jobs.push({
            el: ghost,
            frames: slideFrames(toBox.left - fromBox.left, toBox.top - fromBox.top, 1.06),
            timing: { duration: duration, easing: MOVE_EASING, fill: "both" }
          });

          const start = function(){
            if(settled) return;
            try{
              for(let i=0;i<jobs.length;i++){
                const anim = jobs[i].el.animate(jobs[i].frames, jobs[i].timing);
                if(!anim) throw new Error("BoardFX: animate() returned no animation");
                anims.push(anim);
              }
            }catch(err){ finish(); return; }
            const waits = anims.map(function(a){
              return a && a.finished && typeof a.finished.then === "function" ? a.finished.then(noop, noop) : null;
            });
            if(waits.every(Boolean)) Promise.all(waits).then(finish, finish);
            else setTimeout(finish, duration + 60);
          };

          // Let the overlay paint at its origin for one frame before launching.
          const raf = getRAF();
          if(raf){
            rafA = raf(function(){
              rafA = 0;
              if(settled) return;
              rafB = raf(function(){ rafB = 0; start(); });
            });
          }else{
            start();
          }
        }catch(err){ finish(); }
      });
    }catch(err){
      return Promise.resolve();
    }
  }

  function animateSequence(boardEl, steps, opts){
    try{
      if(prefersReducedMotion()) return Promise.resolve();
      if(!isElementLike(boardEl) || !Array.isArray(steps) || steps.length === 0) return Promise.resolve();
      const options = opts && typeof opts === "object" ? opts : {};
      const list = steps.slice();
      const optionDuration = normalizeDuration(options.duration);
      const base = {
        orientation: options.orientation,
        duration: optionDuration !== null ? optionDuration : (list.length > 2 ? SEQUENCE_MOVE_MS : MOVE_MS)
      };
      let chain = Promise.resolve();
      for(let i=0;i<list.length;i++){
        const step = list[i];
        chain = chain.then(function(){ return animateMove(boardEl, step, base); }).catch(noop);
      }
      return chain.then(noop, noop);
    }catch(err){
      return Promise.resolve();
    }
  }

  /* ------------------------------------------------------------------------
     Public: registerDrag + global pointer handling
     ------------------------------------------------------------------------ */
  const providers = Object.create(null);
  let activeDrag = null;
  let clickSuppressTimer = 0;
  let clickSuppressBound = false;

  function registerDrag(kind, provider){
    if(typeof kind !== "string" || !kind) return;
    if(provider === null || provider === undefined){ delete providers[kind]; return; }
    if(typeof provider === "function") providers[kind] = provider;
  }

  // Prefer a matching board inside #view; fall back to the first matching board anywhere.
  function findBoardForKind(kind){
    const view = typeof document.getElementById === "function" ? document.getElementById("view") : null;
    if(view && typeof view.querySelectorAll === "function"){
      const inside = view.querySelectorAll(".board[data-drag]");
      for(let i=0;i<inside.length;i++){
        if(inside[i].getAttribute("data-drag") === kind) return inside[i];
      }
    }
    const all = document.querySelectorAll(".board[data-drag]");
    for(let i=0;i<all.length;i++){
      if(all[i].getAttribute("data-drag") === kind) return all[i];
    }
    return null;
  }

  function makeTargetSet(raw){
    const set = new Set();
    if(!raw || typeof raw === "string") return set;
    let list = null;
    if(Array.isArray(raw)) list = raw;
    else{
      try{ if(typeof raw[Symbol.iterator] === "function") list = Array.from(raw); }
      catch(err){ list = null; }
    }
    if(!list) return set;
    for(let i=0;i<list.length;i++){
      const t = list[i];
      if(typeof t === "string" && isSquareName(t)) set.add(t);
    }
    return set;
  }

  function boardRectOf(boardEl){
    if(!boardEl || typeof boardEl.getBoundingClientRect !== "function") return null;
    try{
      const r = boardEl.getBoundingClientRect();
      return r && r.width > 0 && r.height > 0 ? r : null;
    }catch(err){ return null; }
  }

  function squareAtPoint(rect, orientation, x, y){
    if(!rect || !(rect.width > 0) || !(rect.height > 0)) return null;
    const rx = x - rect.left, ry = y - rect.top;
    if(!(rx >= 0 && rx < rect.width && ry >= 0 && ry < rect.height)) return null;
    let col = Math.floor(rx / (rect.width / 8));
    let row = Math.floor(ry / (rect.height / 8));
    col = Math.min(7, Math.max(0, col));
    row = Math.min(7, Math.max(0, row));
    const file = orientation === "black" ? 7 - col : col;
    const rank = orientation === "black" ? row : 7 - row;
    return FILES.charAt(file) + (rank + 1);
  }

  function ghostTransform(x, y){
    return "translate3d(" + x + "px, " + y + "px, 0) scale(1.08)";
  }

  function clearBoardVisuals(s){
    if(s.overEl){
      try{ s.overEl.classList.remove("drag-over"); }catch(err){}
    }
    s.overEl = null; s.overSq = null;

    if(s.markers){
      for(let i=0;i<s.markers.length;i++){
        const m = s.markers[i];
        try{
          if(m.cls) m.el.classList.remove(m.cls);
          if(!m.hadAttr) m.el.removeAttribute("data-drag-target");
        }catch(err){}
      }
    }
    s.markers = [];

    if(s.sourceEl){
      try{ s.sourceEl.classList.remove("drag-src"); }catch(err){}
    }
    s.sourceEl = null;

    if(s.visualBoard){
      try{ s.visualBoard.classList.remove("dragging"); }catch(err){}
    }
    s.visualBoard = null;
    s.firstSq = null;
  }

  function applyBoardVisuals(s, board){
    clearBoardVisuals(s);
    if(!board) return;
    s.visualBoard = board;
    try{ board.classList.add("dragging"); }catch(err){}

    const srcEl = findSquare(board, s.fromSq);
    if(srcEl){
      try{ srcEl.classList.add("drag-src"); s.sourceEl = srcEl; }catch(err){}
    }

    s.markers = [];
    s.targets.forEach(function(targetSq){
      const el = findSquare(board, targetSq);
      if(!el) return;
      let hasPiece = false;
      try{ hasPiece = !!(el.querySelector && el.querySelector("img.pc")); }catch(err){}
      const cls = hasPiece ? "cap-dot" : "dot";
      const hadAttr = typeof el.hasAttribute === "function" && el.hasAttribute("data-drag-target");
      const rec = { el: el, cls: null, hadAttr: !!hadAttr };
      try{
        if(!el.classList.contains(cls)){ el.classList.add(cls); rec.cls = cls; }
        if(!hadAttr) el.setAttribute("data-drag-target", "1");
      }catch(err){ return; }
      s.markers.push(rec);
    });

    try{ s.firstSq = typeof board.querySelector === "function" ? board.querySelector(".sq") : null; }
    catch(err){ s.firstSq = null; }
  }

  function syncDragBoard(s){
    const board = findBoardForKind(s.kind);
    if(!board){
      if(s.visualBoard) clearBoardVisuals(s);
      return null;
    }

    const rect = boardRectOf(board);
    if(rect){
      s.boardRect = rect;
      s.orientation = readOrientation(board, s.orientation);
    }

    // Re-apply visuals if the board was swapped or re-rendered in place mid-drag.
    let stale = board !== s.visualBoard;
    if(!stale){
      if(!board.classList.contains("dragging")) stale = true;
      else{
        let first = null;
        try{ first = typeof board.querySelector === "function" ? board.querySelector(".sq") : null; }catch(err){}
        if(first !== s.firstSq) stale = true;
        else if(s.sourceEl && (s.sourceEl.parentNode !== board || !s.sourceEl.classList.contains("drag-src"))) stale = true;
        else{
          for(let i=0;i<s.markers.length;i++){
            const m = s.markers[i];
            if(m.el.parentNode !== board || !m.el.hasAttribute("data-drag-target") || (m.cls && !m.el.classList.contains(m.cls))){
              stale = true; break;
            }
          }
        }
      }
    }
    if(stale) applyBoardVisuals(s, board);
    return board;
  }

  function setHover(s, sq){
    if(s.overSq === sq) return;
    if(s.overEl){
      try{ s.overEl.classList.remove("drag-over"); }catch(err){}
    }
    s.overEl = null; s.overSq = null;
    if(!sq || !s.visualBoard) return;
    const el = findSquare(s.visualBoard, sq);
    if(!el) return;
    try{ el.classList.add("drag-over"); }catch(err){ return; }
    s.overEl = el;
    s.overSq = sq;
  }

  function updateHover(s, x, y){
    let sq = null;
    const board = s.visualBoard;
    if(board){
      if(typeof document.elementFromPoint === "function"){
        let hit = null;
        try{ hit = document.elementFromPoint(x, y); }catch(err){ hit = null; }
        const hitSqEl = hit && typeof hit.closest === "function" ? hit.closest(".sq") : null;
        if(hitSqEl && hitSqEl.closest(".board") === board) sq = hitSqEl.getAttribute("data-sq");
      }
      // Missing / foreign hit (or a re-rendered board): fall back to board coordinates.
      if(!sq) sq = squareAtPoint(s.boardRect, s.orientation, x, y);
    }
    if(!sq || !s.targets.has(sq)) sq = null;
    setHover(s, sq);
  }

  function beginDrag(s, e){
    const current = findBoardForKind(s.kind);
    const board = current || s.boardEl || null;
    const rect = boardRectOf(board) || s.boardRect;
    if(!rect || !(rect.width > 0) || !(rect.height > 0)) return false;
    const cellW = rect.width / 8, cellH = rect.height / 8;
    const body = document.body || document.documentElement;
    if(!body) return false;

    const ghost = document.createElement("img");
    ghost.className = "boardfx-drag-ghost";
    ghost.alt = "";
    ghost.draggable = false;
    ghost.setAttribute("aria-hidden", "true");
    ghost.src = s.pieceSrc;
    ghost.style.width = cellW + "px";
    ghost.style.height = cellH + "px";
    ghost.style.pointerEvents = "none"; // also in boardfx.css; keeps hit-testing safe if CSS lags
    ghost.style.transform = ghostTransform(e.clientX - cellW / 2, e.clientY - cellH / 2);

    s.ghost = ghost;
    s.ghostW = cellW;
    s.ghostH = cellH;
    s.boardRect = rect;
    if(board){
      s.boardEl = board;
      s.orientation = readOrientation(board, s.orientation);
    }
    s.phase = "dragging";

    body.appendChild(ghost);
    if(document.body) document.body.classList.add("dragging-piece");
    applyBoardVisuals(s, board);
    return true;
  }

  function moveDrag(s, e){
    const x = e.clientX, y = e.clientY;
    if(s.ghost) s.ghost.style.transform = ghostTransform(x - s.ghostW / 2, y - s.ghostH / 2);
    syncDragBoard(s);
    updateHover(s, x, y);
  }

  function finishSession(s){
    if(!s) return;
    if(activeDrag === s) activeDrag = null;

    document.removeEventListener("pointermove", onPointerMove, true);
    document.removeEventListener("pointerup", onPointerUp, true);
    document.removeEventListener("pointercancel", onPointerCancel, true);
    window.removeEventListener("blur", onWindowBlur);

    if(s.ghost){
      try{ if(s.ghost.parentNode) s.ghost.parentNode.removeChild(s.ghost); }catch(err){}
      s.ghost = null;
    }
    try{ clearBoardVisuals(s); }catch(err){}
    if(document.body){
      try{ document.body.classList.remove("dragging-piece"); }catch(err){}
    }
  }

  function squareAtRelease(s, x, y){
    const board = findBoardForKind(s.kind);
    let rect = s.boardRect;
    let orientation = s.orientation;
    if(board){
      const currentRect = boardRectOf(board);
      if(currentRect){
        rect = currentRect;
        orientation = readOrientation(board, orientation);
      }
    }
    return squareAtPoint(rect, orientation, x, y);
  }

  function clickSuppressor(e){
    try{
      if(e && typeof e.preventDefault === "function") e.preventDefault();
      if(e && typeof e.stopPropagation === "function") e.stopPropagation();
      if(e && typeof e.stopImmediatePropagation === "function") e.stopImmediatePropagation();
    }catch(err){}
    removeClickSuppressor();
  }

  function removeClickSuppressor(){
    if(clickSuppressTimer){ clearTimeout(clickSuppressTimer); clickSuppressTimer = 0; }
    if(clickSuppressBound){
      document.removeEventListener("click", clickSuppressor, true);
      clickSuppressBound = false;
    }
  }

  function installClickSuppressor(){
    removeClickSuppressor();
    document.addEventListener("click", clickSuppressor, true);
    clickSuppressBound = true;
    clickSuppressTimer = setTimeout(removeClickSuppressor, CLICK_SUPPRESS_MS);
  }

  function onPointerDown(e){
    try{
      if(!e || activeDrag) return;
      if(e.button !== 0) return; // primary button / first touch contact only

      const squareEl = closestEl(e.target, ".sq");
      if(!squareEl) return;
      const boardEl = closestEl(squareEl, ".board[data-drag]");
      if(!boardEl) return;

      const fromSq = squareEl.getAttribute("data-sq");
      if(!isSquareName(fromSq)) return;
      const kind = boardEl.getAttribute("data-drag");
      if(!kind) return;

      const provider = providers[kind];
      if(typeof provider !== "function") return;

      let spec = null;
      try{ spec = provider(boardEl); }catch(err){ return; }
      if(!spec) return;

      let enabled = false, can = false;
      try{
        enabled = !!spec.enabled;
        can = enabled && typeof spec.canDrag === "function" && !!spec.canDrag(fromSq);
      }catch(err){ return; }
      if(!enabled || !can) return;

      let rawTargets = null;
      try{ if(typeof spec.targets === "function") rawTargets = spec.targets(fromSq); }
      catch(err){ rawTargets = null; }

      const pieceImg = typeof squareEl.querySelector === "function" ? squareEl.querySelector("img.pc") : null;
      if(!pieceImg) return;
      const src = pieceImg.getAttribute("src") || pieceImg.src || "";
      if(!src) return;

      activeDrag = {
        pointerId: e.pointerId,
        kind: kind,
        fromSq: fromSq,
        startX: e.clientX,
        startY: e.clientY,
        pieceSrc: src,
        spec: spec,
        targets: makeTargetSet(rawTargets),
        boardEl: boardEl,
        boardRect: boardRectOf(boardEl),
        orientation: readOrientation(boardEl, "white"),
        phase: "pending",
        ghost: null,
        ghostW: 0,
        ghostH: 0,
        visualBoard: null,
        firstSq: null,
        sourceEl: null,
        markers: [],
        overEl: null,
        overSq: null
      };

      document.addEventListener("pointermove", onPointerMove, { capture: true, passive: false });
      document.addEventListener("pointerup", onPointerUp, true);
      document.addEventListener("pointercancel", onPointerCancel, true);
      window.addEventListener("blur", onWindowBlur);
    }catch(err){
      if(activeDrag) finishSession(activeDrag);
    }
  }

  function onPointerMove(e){
    const s = activeDrag;
    if(!s || !e || e.pointerId !== s.pointerId) return;

    if(s.phase === "pending"){
      const dx = e.clientX - s.startX, dy = e.clientY - s.startY;
      if(!(dx * dx + dy * dy > DRAG_THRESHOLD * DRAG_THRESHOLD)) return;
      let started = false;
      try{ started = beginDrag(s, e); }catch(err){ started = false; }
      if(!started){ finishSession(s); return; }
      if(activeDrag !== s) return;
    }

    if(e.cancelable){
      try{ e.preventDefault(); }catch(err){}
    }
    try{ moveDrag(s, e); }catch(err){ finishSession(s); }
  }

  function onPointerUp(e){
    const s = activeDrag;
    if(!s || !e || e.pointerId !== s.pointerId) return;

    // A press that never crossed the threshold is a normal click; leave it alone.
    if(s.phase !== "dragging"){ finishSession(s); return; }

    if(e.cancelable){
      try{ e.preventDefault(); }catch(err){}
    }

    let toSq = null;
    try{ toSq = squareAtRelease(s, e.clientX, e.clientY); }catch(err){ toSq = null; }
    const legal = !!(toSq && s.targets.has(toSq));
    const fromSq = s.fromSq, spec = s.spec;

    finishSession(s);
    installClickSuppressor(); // an actual drag happened, even if it ended outside/illegally

    if(legal && spec && typeof spec.onDrop === "function"){
      try{ spec.onDrop(fromSq, toSq); }
      catch(err){
        if(typeof console !== "undefined" && console.error) console.error("BoardFX: drag onDrop failed", err);
      }
    }
  }

  function onPointerCancel(e){
    const s = activeDrag;
    if(!s || !e || e.pointerId !== s.pointerId) return;
    finishSession(s);
  }

  function onWindowBlur(){
    if(activeDrag) finishSession(activeDrag);
  }

  document.addEventListener("pointerdown", onPointerDown, true);
  window.BoardFX = Object.freeze({
    animateMove: animateMove,
    animateSequence: animateSequence,
    registerDrag: registerDrag
  });
})();
