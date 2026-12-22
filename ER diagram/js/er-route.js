/* Orthogonal connector router for the ER diagram.
 * A grid (10 px cells) knows where the cards are (blocked) and where earlier lines already run (occupied). Every line is an A* search over
 * (cell, axis) states: straight runs are cheap, turns cost a little, running on top of another line costs a lot, so parallel lines
 * keep one lane apart and no line crosses a card. No DOM here. */
(function (global) {
  'use strict';

  var G = 10;                 // cell size (world px)
  var TURN = 5, NEAR = 1.4, SOFT = 6, OCC_SAME = 14, OCC_CROSS = 2.4;
  var MAX_EXPANSIONS = 260000;
  var HW = 3;                 // weighted A*: a slightly greedy heuristic searches far fewer cells and the paths stay straight

  function Router(b) {
    this.x0 = Math.floor(b.x0 / G) * G;
    this.y0 = Math.floor(b.y0 / G) * G;
    this.nx = Math.ceil((b.x1 - this.x0) / G) + 2;
    this.ny = Math.ceil((b.y1 - this.y0) / G) + 2;
    var n = this.nx * this.ny;
    this.blocked = new Uint8Array(n);
    this.near = new Uint8Array(n);
    this.soft = new Uint8Array(n);
    this.occH = new Uint8Array(n);
    this.occV = new Uint8Array(n);
    this.dist = new Float32Array(n * 2);
    this.par = new Int32Array(n * 2);
    this.seen = new Uint32Array(n * 2);
    this.closed = new Uint32Array(n * 2);
    this.stamp = 0;
  }

  function clampi(v, a, b) { return v < a ? a : (v > b ? b : v); }

  Router.prototype._range = function (rect, margin) {
    var minx = rect.x - margin, maxx = rect.x + rect.w + margin, miny = rect.y - margin, maxy = rect.y + rect.h + margin;
    return {
      c0: clampi(Math.ceil((minx - this.x0) / G - 0.5), 0, this.nx - 1), c1: clampi(Math.floor((maxx - this.x0) / G - 0.5), 0, this.nx - 1),
      r0: clampi(Math.ceil((miny - this.y0) / G - 0.5), 0, this.ny - 1), r1: clampi(Math.floor((maxy - this.y0) / G - 0.5), 0, this.ny - 1)
    };
  };
  Router.prototype.addObstacle = function (rect, margin) {
    var r = this._range(rect, margin);
    for (var y = r.r0; y <= r.r1; y++) for (var x = r.c0; x <= r.c1; x++) this.blocked[y * this.nx + x] = 1;
  };
  Router.prototype.addSoft = function (rect) {
    var r = this._range(rect, 0);
    for (var y = r.r0; y <= r.r1; y++) for (var x = r.c0; x <= r.c1; x++) this.soft[y * this.nx + x] = 1;
  };
  Router.prototype.finalize = function () {
    var nx = this.nx, ny = this.ny, b = this.blocked, near = this.near;
    for (var y = 0; y < ny; y++) for (var x = 0; x < nx; x++) {
      var i = y * nx + x;
      if (b[i]) continue;
      if ((x > 0 && b[i - 1]) || (x < nx - 1 && b[i + 1]) || (y > 0 && b[i - nx]) || (y < ny - 1 && b[i + nx])) near[i] = 1;
    }
  };
  Router.prototype.cellOf = function (x, y) {
    return { cx: clampi(Math.round((x - this.x0) / G - 0.5), 0, this.nx - 1), cy: clampi(Math.round((y - this.y0) / G - 0.5), 0, this.ny - 1) };
  };
  Router.prototype.center = function (cx, cy) { return { x: this.x0 + (cx + 0.5) * G, y: this.y0 + (cy + 0.5) * G }; };

  /** Corner points (world coordinates, cell centres) of a route from (sx,sy) to (ex,ey), or null. The route is remembered as occupied. */
  Router.prototype.route = function (sx, sy, ex, ey) {
    var s = this.cellOf(sx, sy), g = this.cellOf(ex, ey), nx = this.nx, ny = this.ny;
    if (s.cx === g.cx && s.cy === g.cy) return [this.center(s.cx, s.cy)];
    var pad = 60;
    var win = { x0: Math.max(0, Math.min(s.cx, g.cx) - pad), x1: Math.min(nx - 1, Math.max(s.cx, g.cx) + pad), y0: Math.max(0, Math.min(s.cy, g.cy) - pad), y1: Math.min(ny - 1, Math.max(s.cy, g.cy) + pad) };
    var cells = this._search(s, g, win);
    if (!cells) cells = this._search(s, g, { x0: 0, x1: nx - 1, y0: 0, y1: ny - 1 });
    if (!cells) return null;
    // corners only
    var out = [cells[0]];
    for (var i = 1; i < cells.length - 1; i++) {
      var a = cells[i - 1], b = cells[i], c = cells[i + 1];
      if ((b.cx - a.cx) !== (c.cx - b.cx) || (b.cy - a.cy) !== (c.cy - b.cy)) out.push(b);
    }
    out.push(cells[cells.length - 1]);
    this._commit(cells);
    var self = this;
    return out.map(function (c) { return self.center(c.cx, c.cy); });
  };

  Router.prototype._commit = function (cells) {
    var nx = this.nx;
    for (var i = 0; i < cells.length; i++) {
      var c = cells[i], idx = c.cy * nx + c.cx, prev = cells[i - 1], next = cells[i + 1];
      var horiz = (prev && prev.cy === c.cy) || (next && next.cy === c.cy), vert = (prev && prev.cx === c.cx) || (next && next.cx === c.cx);
      if (horiz && this.occH[idx] < 200) this.occH[idx]++;
      if (vert && this.occV[idx] < 200) this.occV[idx]++;
    }
  };

  Router.prototype._search = function (s, g, w) {
    var nx = this.nx, blocked = this.blocked, near = this.near, soft = this.soft, occH = this.occH, occV = this.occV;
    var dist = this.dist, par = this.par, seen = this.seen, closed = this.closed;
    var stamp = ++this.stamp;
    var sc = s.cy * nx + s.cx, gc = g.cy * nx + g.cx, gcx = g.cx, gcy = g.cy;
    var hf = [], hs = [];
    function push(f, st) {
      var i = hf.length; hf.push(f); hs.push(st);
      while (i > 0) { var p = (i - 1) >> 1; if (hf[p] <= f) break; hf[i] = hf[p]; hs[i] = hs[p]; i = p; }
      hf[i] = f; hs[i] = st;
    }
    function pop() {
      var topF = hf[0], topS = hs[0], lastF = hf.pop(), lastS = hs.pop(), n = hf.length;
      if (n) {
        var i = 0;
        for (;;) {
          var l = 2 * i + 1; if (l >= n) break;
          var r = l + 1, m = (r < n && hf[r] < hf[l]) ? r : l;
          if (hf[m] >= lastF) break;
          hf[i] = hf[m]; hs[i] = hs[m]; i = m;
        }
        hf[i] = lastF; hs[i] = lastS;
      }
      return topS;
    }
    function h(c) { var x = c % nx, y = (c / nx) | 0; return Math.abs(x - gcx) + Math.abs(y - gcy); }
    var self = this;
    function relax(ns, ng, from) {
      if (seen[ns] !== stamp || ng < dist[ns]) { seen[ns] = stamp; dist[ns] = ng; par[ns] = from; push(ng + h(ns >> 1) * HW, ns); }
    }
    for (var a0 = 0; a0 < 2; a0++) { var s0 = sc * 2 + a0; seen[s0] = stamp; dist[s0] = 0; par[s0] = -1; push(h(sc) * HW, s0); }
    var expansions = 0;
    while (hf.length) {
      var st = pop();
      if (closed[st] === stamp) continue;
      closed[st] = stamp;
      var c = st >> 1, a = st & 1, gcost = dist[st];
      if (c === gc) {
        var path = [], cur = st, last = -1;
        while (cur !== -1) { var cc = cur >> 1; if (cc !== last) { path.push({ cx: cc % nx, cy: (cc / nx) | 0 }); last = cc; } cur = par[cur]; }
        return path.reverse();
      }
      if (++expansions > MAX_EXPANSIONS) return null;
      relax(st ^ 1, gcost + TURN, st);
      var cx = c % nx, cy = (c / nx) | 0;
      for (var d = -1; d <= 1; d += 2) {
        var nc;
        if (a === 0) { var ncx = cx + d; if (ncx < w.x0 || ncx > w.x1) continue; nc = c + d; }
        else { var ncy = cy + d; if (ncy < w.y0 || ncy > w.y1) continue; nc = c + d * nx; }
        if (blocked[nc] && nc !== gc && nc !== sc) continue;
        var cost = 1;
        if (near[nc]) cost += NEAR;
        if (soft[nc]) cost += SOFT;
        if (a === 0) cost += occH[nc] * OCC_SAME + occV[nc] * OCC_CROSS; else cost += occV[nc] * OCC_SAME + occH[nc] * OCC_CROSS;
        relax(nc * 2 + a, gcost + cost, st);
      }
    }
    return null;
  };

  /** Polyline -> SVG path with rounded corners (radius r). */
  function roundedPath(pts, r) {
    if (!pts.length) return '';
    var d = ['M' + pts[0].x.toFixed(1) + ' ' + pts[0].y.toFixed(1)];
    for (var i = 1; i < pts.length - 1; i++) {
      var p0 = pts[i - 1], p1 = pts[i], p2 = pts[i + 1];
      var l1 = Math.abs(p1.x - p0.x) + Math.abs(p1.y - p0.y), l2 = Math.abs(p2.x - p1.x) + Math.abs(p2.y - p1.y);
      var rr = Math.min(r, l1 / 2, l2 / 2);
      if (rr < 1) { d.push('L' + p1.x.toFixed(1) + ' ' + p1.y.toFixed(1)); continue; }
      var ax = p1.x - rr * Math.sign(p1.x - p0.x), ay = p1.y - rr * Math.sign(p1.y - p0.y);
      var bx = p1.x + rr * Math.sign(p2.x - p1.x), by = p1.y + rr * Math.sign(p2.y - p1.y);
      d.push('L' + ax.toFixed(1) + ' ' + ay.toFixed(1) + 'Q' + p1.x.toFixed(1) + ' ' + p1.y.toFixed(1) + ' ' + bx.toFixed(1) + ' ' + by.toFixed(1));
    }
    var last = pts[pts.length - 1];
    d.push('L' + last.x.toFixed(1) + ' ' + last.y.toFixed(1));
    return d.join('');
  }

  global.ERRoute = { Router: Router, roundedPath: roundedPath, CELL: G };
})(window);
