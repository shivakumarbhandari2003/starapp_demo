/* StarApp ER diagram: renders window.ER_SCHEMA (generated from the live database) as an interactive SVG.
 * Pan / zoom / selection zoom, draggable cards, hover tooltips, click-to-inspect drawer, searchable, legend toggles, SVG / PNG / JSON export. */
(function () {
  'use strict';

  var S = window.ER_SCHEMA, L = window.ERLayout;
  if (!S || !L) {
    document.body.innerHTML = '<p style="font:16px sans-serif;padding:28px">The diagram data is missing. Run <code>python scripts/gen_er_site.py</code> and reload.</p>';
    return;
  }

  var NS = 'http://www.w3.org/2000/svg';
  var CARD_W = L.CARD_W, HEAD_H = L.HEAD_H, ROW_H = L.ROW_H;
  var MIN_K = 0.06, MAX_K = 3;
  var LS_KEY = 'starapp-er-layout-v1';
  var DRAWER_W = 410;

  /* ------------------------------------------------------------------ SVG styles (inside the SVG, so an exported file looks the same) */
  var SVG_CSS = `.panel-rect { fill: color-mix(in srgb, var(--c) 6%, white); fill: color-mix(in srgb, var(--c) 6%, white); stroke: color-mix(in srgb, var(--c) 40%, white); stroke-width: 1.4; }
.panel-bar { fill: var(--c); }
.panel-title { font: 700 17px "Segoe UI", Inter, Helvetica, Arial, sans-serif; fill: var(--c); }
.panel-sub { font: 500 11.5px "Segoe UI", Inter, Helvetica, Arial, sans-serif; fill: #64748B; }
.card { fill: #fff; stroke: #CFD8E3; stroke-width: 1; }
.head { fill: var(--c); }
.head-text { font: 700 12.5px "Segoe UI", Inter, Helvetica, Arial, sans-serif; fill: #fff; }
.chip-text { font: 600 10.5px "Segoe UI", Inter, Helvetica, Arial, sans-serif; fill: rgba(255,255,255,.9); }
.row-bg { fill: transparent; }
.rn { font: 500 11.5px ui-monospace, "Cascadia Mono", Consolas, monospace; fill: #1F2A37; }
.rt { font: 500 10.5px "Segoe UI", Inter, Helvetica, Arial, sans-serif; fill: #8A97A8; text-anchor: end; }
.rn.is-pk { font-weight: 700; }
.badge-bg.pk { fill: #FEF3C7; } .badge-t.pk { fill: #B45309; }
.badge-bg.fk { fill: #DBEAFE; } .badge-t.fk { fill: #1D4ED8; }
.badge-bg.lk { fill: #EDE9FE; } .badge-t.lk { fill: #6D28D9; }
.badge-t { font: 700 8.5px "Segoe UI", Inter, Helvetica, Arial, sans-serif; text-anchor: middle; }
.foot { font: italic 500 10.5px "Segoe UI", Inter, Helvetica, Arial, sans-serif; fill: #8A97A8; }
.row-sep { stroke: #EEF2F6; stroke-width: 1; }
.far-text { font: 700 13px "Segoe UI", Inter, Helvetica, Arial, sans-serif; fill: #1F2A37; text-anchor: middle; dominant-baseline: central; display: none; }
.line { fill: none; stroke: var(--c); stroke-width: 1.7; stroke-opacity: .78; stroke-linejoin: round; transition: opacity .15s ease, stroke-width .15s ease; }
.rel.lk .line { stroke-dasharray: 7 5; }
.mk { fill: none; stroke: var(--c); stroke-width: 1.6; stroke-opacity: .85; stroke-linecap: round; }
.mk-hole { fill: #fff; }
.hit { fill: none; stroke: transparent; stroke-width: 12; cursor: pointer; }

.tbl { cursor: grab; }
.tbl.dragging { cursor: grabbing; }
.tbl-in { transition: opacity .18s ease; }
.tbl-in .card { transition: stroke .15s ease, stroke-width .15s ease; }
.tbl.is-sel .card, .tbl.is-focus .card { stroke: var(--c); stroke-width: 2.2; }
.has-focus .tbl-in { opacity: .26; }
.has-focus .tbl.is-focus .tbl-in, .has-focus .tbl.is-nb .tbl-in { opacity: 1; }
.has-focus .rel { opacity: .14; }
.has-focus .rel.is-on { opacity: 1; }
.rel.is-on .line { stroke-width: 2.6; stroke-opacity: 1; }
.rel.is-on .mk { stroke-width: 2.1; stroke-opacity: 1; }
.row:hover .row-bg { fill: #EAF3FE; }
.row.is-match .row-bg { fill: #FFF4CC; }
.tbl.is-match .card { stroke: #F59E0B; stroke-width: 2.4; }
.lines-smart .rel.hub:not(.is-on), .lines-sel .rel:not(.is-on) { display: none; }
.rt.hub { font-weight: 700; }
.is-hidden { display: none; }

/* far zoom: only the table names, big enough to read */
.lod-far .rows, .lod-far .foot, .lod-far .head-text, .lod-far .chip-text, .lod-far .mk { display: none; }
.lod-far .far-text { display: block; }
.lod-far .card { fill: color-mix(in srgb, var(--c) 11%, white); stroke: var(--c); stroke-width: 1.6; }
.lod-far .head { opacity: .0; }
.lod-far .line { stroke-width: 2.2; }
.lod-far .panel-sub { display: none; }

@keyframes tbl-in { from { opacity: 0; transform: translateY(14px); } to { opacity: 1; transform: none; } }
@keyframes rel-in { from { opacity: 0; } to { opacity: 1; } }
.anim .tbl-in { animation: tbl-in .5s cubic-bezier(.2,.7,.2,1) both; animation-delay: var(--d, 0ms); }
.anim .rel { animation: rel-in .9s ease both; animation-delay: 420ms; }
@media (prefers-reduced-motion: reduce) { .anim .tbl-in, .anim .rel { animation: none; } .drawer { transition: none; } }`;

  /* ------------------------------------------------------------------ helpers */
  function $(sel, root) { return (root || document).querySelector(sel); }
  function $$(sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }
  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); }
  function fmt(n) { return Number(n).toLocaleString('en-US'); }
  function clamp(v, a, b) { return Math.max(a, Math.min(b, v)); }
  function svgEl(tag, attrs, parent, text) {
    var n = document.createElementNS(NS, tag);
    if (attrs) Object.keys(attrs).forEach(function (k) { n.setAttribute(k, attrs[k]); });
    if (text != null) n.textContent = text;
    if (parent) parent.appendChild(n);
    return n;
  }

  /* ------------------------------------------------------------------ data indexes */
  var tables = new Map(S.tables.map(function (t) { return [t.name, t]; }));
  var doms = new Map(S.domains.map(function (d) { return [d.key, d]; }));
  var relsOf = new Map(S.tables.map(function (t) { return [t.name, []]; }));
  S.relations.forEach(function (r) { relsOf.get(r.child).push(r); if (r.parent !== r.child) relsOf.get(r.parent).push(r); });
  var colInfo = new Map();     // "table.column" -> {pk, fk, lk, uq, outs:[rel], ins:[rel]}
  function ci(t, c) { var k = t + '.' + c; if (!colInfo.has(k)) colInfo.set(k, { pk: false, fk: false, lk: false, uq: false, outs: [], ins: [] }); return colInfo.get(k); }
  S.tables.forEach(function (t) {
    t.columns.forEach(function (c) { var i = ci(t.name, c.name); i.pk = c.pk > 0; });
    t.uniques.forEach(function (u) { if (u.length === 1) ci(t.name, u[0]).uq = true; });
  });
  S.relations.forEach(function (r) {
    r.cols.forEach(function (c) { var i = ci(r.child, c.child); if (r.kind === 'fk') i.fk = true; else i.lk = true; i.outs.push(r); });
    ci(r.parent, r.parentCol).ins.push(r);
  });
  // shared tables: a table that tables of other domains point at 5 or more times (users, badges, bands, performance_cycles).
  // Those cross-domain links are shown as a tag on the column and drawn when you hover; they are what turns a full drawing into a hairball.
  var crossIn = new Map();
  S.relations.forEach(function (r) { if (tables.get(r.child).domain !== tables.get(r.parent).domain) crossIn.set(r.parent, (crossIn.get(r.parent) || 0) + 1); });
  var hubs = new Set();
  crossIn.forEach(function (n, t) { if (n >= 5) hubs.add(t); });
  S.relations.forEach(function (r) { r.hub = hubs.has(r.parent) && tables.get(r.child).domain !== tables.get(r.parent).domain; });
  var keyCols = new Map();
  S.tables.forEach(function (t) {
    keyCols.set(t.name, new Set(t.columns.filter(function (c) { var i = ci(t.name, c.name); return i.pk || i.outs.length || i.ins.length; }).map(function (c) { return c.name; })));
  });
  function domOf(name) { return doms.get(tables.get(name).domain) || { name: 'Other', color: '#8D5B4C' }; }
  function relColor(r) { return domOf(r.child).color; }

  /* ------------------------------------------------------------------ state */
  var svg = $('#er-svg'), wrap = $('#canvas-wrap'), tip = $('#tip'), drawer = $('#drawer');
  var st = {
    mode: 'keys', tool: 'pan', sel: null, hover: null, hoverRel: null,
    hiddenDomains: new Set(), kinds: { fk: true, logical: true },
    pos: {}, panels: {}, drag: null, anim: 0
  };
  var view = { k: 1, x: 0, y: 0 };
  var vp, layerPanels, layerRels, layerTables;
  var router = null, linesMode = 'smart', STUB = 20, restTimer = 0;
  var tEls = new Map(), rEls = new Map(), pEls = new Map(), rowY = new Map(), visMap = new Map();

  /* ------------------------------------------------------------------ saved card positions (per columns mode) */
  function loadSaved() { try { return JSON.parse(localStorage.getItem(LS_KEY + ':' + st.mode)) || {}; } catch (e) { return {}; } }
  function saveSaved() {
    var out = {};
    Object.keys(st.pos).forEach(function (n) { if (st.moved && st.moved[n]) out[n] = [Math.round(st.pos[n].x), Math.round(st.pos[n].y)]; });
    try { if (Object.keys(out).length) localStorage.setItem(LS_KEY + ':' + st.mode, JSON.stringify(out)); else localStorage.removeItem(LS_KEY + ':' + st.mode); } catch (e) { /* private mode */ }
  }

  /* ------------------------------------------------------------------ build the diagram */
  function build(animate) {
    svg.innerHTML = '';
    tEls.clear(); rEls.clear(); pEls.clear(); rowY.clear(); visMap.clear();
    svgEl('style', null, svg, SVG_CSS);
    var defs = svgEl('defs', null, svg);
    var f = svgEl('filter', { id: 'shadow', x: '-10%', y: '-10%', width: '120%', height: '125%' }, defs);
    svgEl('feDropShadow', { dx: 0, dy: 2, stdDeviation: 3, 'flood-color': '#0F172A', 'flood-opacity': 0.10 }, f);
    vp = svgEl('g', { id: 'viewport' }, svg);
    layerPanels = svgEl('g', { id: 'layer-panels' }, vp);
    layerRels = svgEl('g', { id: 'layer-rels' }, vp);
    layerTables = svgEl('g', { id: 'layer-tables' }, vp);

    S.tables.forEach(function (t) { visMap.set(t.name, L.visibleColumns(t, st.mode, keyCols.get(t.name))); });
    var lay = L.computeLayout(S, function (n) { return visMap.get(n); });
    st.pos = lay.pos;
    st.moved = {};
    var saved = loadSaved();
    Object.keys(saved).forEach(function (n) { if (st.pos[n]) { st.pos[n].x = saved[n][0]; st.pos[n].y = saved[n][1]; st.moved[n] = true; } });
    refreshPanels();

    S.domains.forEach(function (d) { buildPanel(d); });
    S.relations.forEach(function (r) { buildRel(r); });
    var delay = 0;
    S.domains.forEach(function (d) { d.columns.forEach(function (col) { col.forEach(function (n) { buildTable(tables.get(n), delay); delay += 22; }); }); });
    S.tables.forEach(function (t) { if (!tEls.has(t.name)) buildTable(t, delay); });
    svg.classList.toggle('anim', !!animate);
    if (animate) setTimeout(function () { svg.classList.remove('anim'); }, 1800);
    applyVisibility(true);
    rebuildRouter(); routeAll();
    applyFocus();
    setView(view);
  }

  function refreshPanels() {
    S.domains.forEach(function (d) {
      var names = d.columns.flat().concat(S.tables.filter(function (t) { return t.domain === d.key; }).map(function (t) { return t.name; }));
      st.panels[d.key] = L.panelBounds(names, st.pos);
    });
  }
  function placePanel(d) {
    var o = pEls.get(d.key), b = st.panels[d.key];
    if (!o || !b) return;
    o.rect.setAttribute('x', b.x); o.rect.setAttribute('y', b.y); o.rect.setAttribute('width', b.w); o.rect.setAttribute('height', b.h);
    o.bar.setAttribute('x', b.x); o.bar.setAttribute('y', b.y);
    o.title.setAttribute('x', b.x + 22); o.title.setAttribute('y', b.y + 36);
    o.sub.setAttribute('x', b.x + 22); o.sub.setAttribute('y', b.y + 54);
  }
  function buildPanel(d) {
    var g = svgEl('g', { class: 'panel', 'data-d': d.key, style: '--c:' + d.color }, layerPanels);
    var rect = svgEl('rect', { class: 'panel-rect', rx: 16 }, g);
    var bar = svgEl('rect', { class: 'panel-bar', width: 6, height: 46, rx: 3 }, g);
    var n = d.columns.flat().length;
    var title = svgEl('text', { class: 'panel-title' }, g, d.name);
    var sub = svgEl('text', { class: 'panel-sub' }, g, n + ' tables');
    pEls.set(d.key, { g: g, rect: rect, bar: bar, title: title, sub: sub });
    placePanel(d);
  }

  var ICON = { pk: 'PK', fk: 'FK', lk: 'LK' };
  function buildTable(t, delay) {
    var p = st.pos[t.name], vis = visMap.get(t.name), color = domOf(t.name).color;
    var g = svgEl('g', { class: 'tbl', 'data-t': t.name, transform: 'translate(' + p.x + ',' + p.y + ')', style: '--c:' + color }, layerTables);
    var inn = svgEl('g', { class: 'tbl-in', style: '--d:' + (delay || 0) + 'ms' }, g);
    svgEl('rect', { class: 'card', width: CARD_W, height: p.h, rx: 10, filter: 'url(#shadow)' }, inn);
    svgEl('path', { class: 'head', d: 'M0,' + HEAD_H + 'V10Q0,0 10,0H' + (CARD_W - 10) + 'Q' + CARD_W + ',0 ' + CARD_W + ',10V' + HEAD_H + 'Z' }, inn);
    svgEl('text', { class: 'head-text', x: 14, y: HEAD_H / 2 + 4.5 }, inn, t.name);
    svgEl('text', { class: 'chip-text', x: CARD_W - 12, y: HEAD_H / 2 + 4, 'text-anchor': 'end' }, inn, fmt(t.rows) + (t.rows === 1 ? ' row' : ' rows'));
    // far-zoom label: the name on up to 3 lines, centred in the card
    var far = svgEl('text', { class: 'far-text', x: CARD_W / 2, y: p.h / 2 }, inn);
    var lines = wrapName(t.name, 16);
    lines.forEach(function (ln, i) { svgEl('tspan', { x: CARD_W / 2, dy: i === 0 ? (-(lines.length - 1) * 0.55) + 'em' : '1.1em' }, far, ln); });
    var rows = svgEl('g', { class: 'rows' }, inn);
    var ry = {};
    vis.cols.forEach(function (c, i) {
      var y = HEAD_H + i * ROW_H, info = ci(t.name, c.name);
      var row = svgEl('g', { class: 'row', 'data-c': c.name }, rows);
      svgEl('rect', { class: 'row-bg', x: 1, y: y, width: CARD_W - 2, height: ROW_H }, row);
      if (i > 0) svgEl('line', { class: 'row-sep', x1: 10, x2: CARD_W - 10, y1: y, y2: y }, row);
      var kind = info.pk ? 'pk' : (info.fk ? 'fk' : (info.lk ? 'lk' : ''));
      if (kind) {
        svgEl('rect', { class: 'badge-bg ' + kind, x: 9, y: y + 4.5, width: 20, height: 12, rx: 3 }, row);
        svgEl('text', { class: 'badge-t ' + kind, x: 19, y: y + 13.4 }, row, info.pk && info.fk ? 'PK' : ICON[kind]);
      }
      svgEl('text', { class: 'rn' + (info.pk ? ' is-pk' : ''), x: 38, y: y + 14.5 }, row, c.name);
      var hubRel = info.outs.filter(function (r) { return r.hub; })[0];
      if (hubRel) svgEl('text', { class: 'rt hub', x: CARD_W - 12, y: y + 14.2, fill: domOf(hubRel.parent).color }, row, '\u2192 ' + hubRel.parent);
      else svgEl('text', { class: 'rt', x: CARD_W - 12, y: y + 14.2 }, row, c.type);
      ry[c.name] = y + ROW_H / 2;
    });
    if (vis.hidden) svgEl('text', { class: 'foot', x: 38, y: HEAD_H + vis.cols.length * ROW_H + 15 }, inn, '+ ' + vis.hidden + ' more column' + (vis.hidden === 1 ? '' : 's'));
    rowY.set(t.name, ry);
    tEls.set(t.name, { g: g, far: far, lines: lines });
  }
  function wrapName(name, max) {
    var parts = name.split('_'), out = [], cur = '';
    parts.forEach(function (w) {
      if (cur && (cur + '_' + w).length > max) { out.push(cur + '_'); cur = w; } else { cur = cur ? cur + '_' + w : w; }
    });
    out.push(cur);
    return out.slice(0, 3);
  }

  /* ------------------------------------------------------------------ relation lines */
  function buildRel(r) {
    var g = svgEl('g', { class: 'rel ' + (r.kind === 'fk' ? 'fk' : 'lk') + (r.hub ? ' hub' : ''), 'data-r': r.id, style: '--c:' + relColor(r) }, layerRels);
    var hit = svgEl('path', { class: 'hit' }, g);
    var line = svgEl('path', { class: 'line' }, g);
    var m1 = svgEl('path', { class: 'mk' }, g), m2 = svgEl('path', { class: 'mk' }, g);
    var h1 = svgEl('path', { class: 'mk mk-hole' }, g), h2 = svgEl('path', { class: 'mk mk-hole' }, g);
    rEls.set(r.id, { routed: false, ortho: false, g: g, rel: r, hit: hit, line: line, m1: m1, m2: m2, h1: h1, h2: h2 });
  }
  function anchorY(table, col) {
    var ry = rowY.get(table), p = st.pos[table];
    return p.y + (ry && ry[col] != null ? ry[col] : HEAD_H / 2);
  }
  /* end symbol at (x,y); d = +1 when the line runs to the right of the card edge, -1 to the left */
  function endSymbol(x, y, d, type) {
    if (type === 'many') return { m: 'M' + (x + d * 13) + ',' + y + 'L' + x + ',' + (y - 6) + 'M' + (x + d * 13) + ',' + y + 'L' + x + ',' + y + 'M' + (x + d * 13) + ',' + y + 'L' + x + ',' + (y + 6), h: '' };
    if (type === 'one') return { m: 'M' + (x + d * 7) + ',' + (y - 6) + 'V' + (y + 6) + 'M' + (x + d * 12) + ',' + (y - 6) + 'V' + (y + 6), h: '' };
    var cx = x + d * 16, r = 3.8;       // zero or one: a bar and a ring
    return { m: 'M' + (x + d * 7) + ',' + (y - 6) + 'V' + (y + 6), h: 'M' + (cx - r) + ',' + y + 'a' + r + ',' + r + ' 0 1,0 ' + (2 * r) + ',0a' + r + ',' + r + ' 0 1,0 ' + (-2 * r) + ',0' };
  }
  function geom(r) {
    var pc = st.pos[r.child], pp = st.pos[r.parent];
    var cy = anchorY(r.child, r.childCol), py = anchorY(r.parent, r.parentCol), sx, ex, sd, ed;
    if (r.child === r.parent) { sx = ex = pc.x + CARD_W; sd = ed = 1; }
    else if (pc.x + CARD_W + 24 <= pp.x) { sx = pc.x + CARD_W; sd = 1; ex = pp.x; ed = -1; }
    else if (pp.x + CARD_W + 24 <= pc.x) { sx = pc.x; sd = -1; ex = pp.x + CARD_W; ed = 1; }
    else { sx = pc.x + CARD_W; ex = pp.x + CARD_W; sd = ed = 1; }          // same column: both leave on the right
    return { sx: sx, ex: ex, sd: sd, ed: ed, cy: cy, py: py, self: r.child === r.parent };
  }
  function bezierD(g) {
    var c1, c2, o;
    if (g.self) { o = 48 + Math.min(40, Math.abs(g.cy - g.py) * 0.25); c1 = g.sx + o; c2 = g.ex + o; }
    else if (g.sd !== g.ed) { o = clamp(Math.abs(g.ex - g.sx) * 0.45, 40, 240); c1 = g.sx + g.sd * o; c2 = g.ex + g.ed * o; }
    else { o = 60 + Math.abs(g.py - g.cy) * 0.12; c1 = g.sx + g.sd * o; c2 = g.ex + g.ed * o; }
    return 'M' + g.sx + ',' + g.cy + 'C' + c1 + ',' + g.cy + ' ' + c2 + ',' + g.py + ' ' + g.ex + ',' + g.py;
  }
  function snapEnd(pts, i, j, t) {          // put the end corner exactly on the anchor row and keep its segment straight
    var p = pts[i], q = pts[j];
    if (p.x === q.x) q.x = t.x; else q.y = t.y;
    pts[i] = { x: t.x, y: t.y };
  }
  function orthoD(g) {
    if (g.self) { var o = 30; return ERRoute.roundedPath([{ x: g.sx, y: g.cy }, { x: g.sx + o, y: g.cy }, { x: g.sx + o, y: g.py }, { x: g.ex, y: g.py }], 9); }
    if (!router) return null;
    var a = { x: g.sx + g.sd * STUB, y: g.cy }, b = { x: g.ex + g.ed * STUB, y: g.py };
    var pts = router.route(a.x, a.y, b.x, b.y);
    if (!pts) return null;
    if (pts.length < 2) pts = [{ x: a.x, y: a.y }, { x: b.x, y: b.y }];
    else { snapEnd(pts, 0, 1, a); snapEnd(pts, pts.length - 1, pts.length - 2, b); }
    return ERRoute.roundedPath([{ x: g.sx, y: g.cy }].concat(pts, [{ x: g.ex, y: g.py }]), 9);
  }
  function paint(o, r, g, d) {
    o.line.setAttribute('d', d); o.hit.setAttribute('d', d);
    var child = endSymbol(g.sx, g.cy, g.sd, r.oneToOne ? 'zeroone' : 'many');
    var parent = endSymbol(g.ex, g.py, g.ed, r.optional ? 'zeroone' : 'one');
    o.m1.setAttribute('d', child.m); o.h1.setAttribute('d', child.h);
    o.m2.setAttribute('d', parent.m); o.h2.setAttribute('d', parent.h);
  }
  function routeRel(r) {
    var o = rEls.get(r.id);
    if (!o) return;
    var g = geom(r), d = orthoD(g);
    o.ortho = !!d;
    paint(o, r, g, d || bezierD(g));
    o.routed = true;
  }
  function routeFast(r) {                     // while a card is being dragged: cheap curve, the neat route is rebuilt on drop
    var o = rEls.get(r.id);
    if (!o || !o.routed) return;
    var g = geom(r); paint(o, r, g, bezierD(g)); o.ortho = false;
  }
  function ensureRoute(r) { var o = rEls.get(r.id); if (o && !o.routed) routeRel(r); }

  function hiddenDomain(name) { return st.hiddenDomains.has(tables.get(name).domain); }
  function relShown(r) { return !hiddenDomain(r.child) && !hiddenDomain(r.parent) && st.kinds[r.kind === 'fk' ? 'fk' : 'logical']; }
  function drawnByDefault(r) { return relShown(r) && (linesMode === 'all' || (linesMode === 'smart' && !r.hub)); }
  function rebuildRouter() {
    var x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    S.domains.forEach(function (d) { var b = st.panels[d.key]; if (b) { x0 = Math.min(x0, b.x); y0 = Math.min(y0, b.y); x1 = Math.max(x1, b.x + b.w); y1 = Math.max(y1, b.y + b.h); } });
    if (x0 === Infinity) { router = null; return; }
    router = new ERRoute.Router({ x0: x0 - 240, y0: y0 - 240, x1: x1 + 240, y1: y1 + 240 });
    tables.forEach(function (t, name) { if (!hiddenDomain(name)) router.addObstacle(st.pos[name], 8); });
    S.domains.forEach(function (d) { var b = st.panels[d.key]; if (b && !st.hiddenDomains.has(d.key)) router.addSoft({ x: b.x, y: b.y, w: b.w, h: L.PANEL_HEAD }); });
    router.finalize();
    rEls.forEach(function (o) { o.routed = false; });
  }
  function relDistance(r) { var a = st.pos[r.child], b = st.pos[r.parent]; return Math.abs(a.x - b.x) + Math.abs(a.y - b.y); }
  /* The lines that are drawn now are routed first (short ones first, so they get the straight lanes), the hidden hub lines follow.
   * Work is cut into ~12 ms slices so the page never freezes; until a line is routed it shows as a plain curve. */
  var routeToken = 0;
  function routeAll() {
    clearTimeout(restTimer);
    var token = ++routeToken, byDist = function (a, b) { return relDistance(a) - relDistance(b); };
    var eager = S.relations.filter(drawnByDefault).sort(byDist);
    var rest = S.relations.filter(function (r) { return relShown(r) && !drawnByDefault(r); }).sort(byDist);
    eager.forEach(function (r) { var o = rEls.get(r.id), g = geom(r); paint(o, r, g, bezierD(g)); o.ortho = false; });
    var queue = eager.concat(rest), i = 0;
    (function step() {
      if (token !== routeToken) return;
      var t0 = performance.now();
      while (i < queue.length && performance.now() - t0 < 12) { var r = queue[i++]; if (!rEls.get(r.id).routed) routeRel(r); }
      if (i < queue.length) restTimer = setTimeout(step, 0);
    })();
  }

  /* ------------------------------------------------------------------ visibility, focus, matches */
  function applyVisibility(skipRoute) {
    tEls.forEach(function (o, name) { o.g.classList.toggle('is-hidden', st.hiddenDomains.has(tables.get(name).domain)); });
    pEls.forEach(function (o, key) { o.g.classList.toggle('is-hidden', st.hiddenDomains.has(key)); });
    rEls.forEach(function (o) {
      var r = o.rel, off = st.hiddenDomains.has(tables.get(r.child).domain) || st.hiddenDomains.has(tables.get(r.parent).domain) || !st.kinds[r.kind === 'fk' ? 'fk' : 'logical'];
      o.g.classList.toggle('is-hidden', off);
    });
    if (!skipRoute) { rebuildRouter(); routeAll(); }
  }
  function applyFocus() {
    var f = st.hover || st.sel, hr = st.hoverRel, nb = new Set();
    if (f) { nb.add(f); relsOf.get(f).forEach(function (r) { nb.add(r.child); nb.add(r.parent); }); }
    if (hr) { nb.add(hr.child); nb.add(hr.parent); }
    svg.classList.toggle('has-focus', !!(f || hr));
    tEls.forEach(function (o, name) {
      o.g.classList.toggle('is-focus', name === f || (!!hr && (name === hr.child || name === hr.parent)));
      o.g.classList.toggle('is-nb', nb.has(name) && name !== f);
      o.g.classList.toggle('is-sel', name === st.sel);
    });
    rEls.forEach(function (o) {
      var r = o.rel, on = (f && (r.child === f || r.parent === f)) || hr === r;
      if (on && relShown(r)) ensureRoute(r);
      o.g.classList.toggle('is-on', !!on);
    });
  }
  function markMatches(q) {
    q = (q || '').trim().toLowerCase();
    tEls.forEach(function (o, name) {
      var t = tables.get(name), hitT = !!q && name.toLowerCase().indexOf(q) >= 0;
      o.g.classList.toggle('is-match', hitT);
      $$('.row', o.g).forEach(function (row) { row.classList.toggle('is-match', !!q && row.getAttribute('data-c').toLowerCase().indexOf(q) >= 0); });
    });
  }

  /* ------------------------------------------------------------------ view: pan, zoom, fit, animation */
  function setView(v) {
    view.k = clamp(v.k, MIN_K, MAX_K); view.x = v.x; view.y = v.y;
    vp.setAttribute('transform', 'translate(' + view.x + ' ' + view.y + ') scale(' + view.k + ')');
    $('#zoom-badge').textContent = Math.round(view.k * 100) + '%';
    if ((view.k < 0.36) !== lodFar) updateLod(); else scheduleLod();     // crossing the threshold switches at once, font sizes follow on the next frame
  }
  var lodRaf = 0, lodFar = null;
  function scheduleLod() { if (!lodRaf) lodRaf = requestAnimationFrame(function () { lodRaf = 0; updateLod(); }); }
  function updateLod() {
    var far = view.k < 0.36;
    svg.classList.toggle('lod-far', far);
    pEls.forEach(function (o) { o.title.style.fontSize = Math.max(17, Math.min(70, 17 / view.k * 0.9)) + 'px'; });
    if (far) {
      var want = Math.min(44, 13 / view.k);
      tEls.forEach(function (o) {
        var longest = Math.max.apply(null, o.lines.map(function (s) { return s.length; }));
        o.far.style.fontSize = Math.min(want, (CARD_W - 30) / (longest * 0.62)) + 'px';
      });
    }
    lodFar = far;
  }
  function availW() { return wrap.clientWidth - (st.sel && drawer.classList.contains('is-open') && window.innerWidth > 900 ? DRAWER_W : 0); }
  function fitTo(r, pad, maxK) {
    var W = availW(), H = wrap.clientHeight;
    var k = clamp(Math.min((W - pad * 2) / r.w, (H - pad * 2) / r.h), MIN_K, maxK || 1.3);
    return { k: k, x: (W - r.w * k) / 2 - r.x * k, y: (H - r.h * k) / 2 - r.y * k };
  }
  function visibleBounds() {
    var x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    S.domains.forEach(function (d) {
      var b = st.panels[d.key];
      if (!b || st.hiddenDomains.has(d.key)) return;
      x0 = Math.min(x0, b.x); y0 = Math.min(y0, b.y); x1 = Math.max(x1, b.x + b.w); y1 = Math.max(y1, b.y + b.h);
    });
    return x0 === Infinity ? { x: 0, y: 0, w: 1000, h: 700 } : { x: x0, y: y0, w: x1 - x0, h: y1 - y0 };
  }
  function fitView(animate) { goTo(fitTo(visibleBounds(), 40, 1), animate); }
  function goTo(target, animate) {
    cancelAnimationFrame(st.anim);
    if (!animate) { setView(target); return; }
    var from = { k: view.k, x: view.x, y: view.y }, t0 = performance.now(), dur = 420;
    (function step() {
      var t = Math.min(1, (performance.now() - t0) / dur), e = t < .5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
      var k = Math.exp(Math.log(from.k) + (Math.log(target.k) - Math.log(from.k)) * e);
      setView({ k: k, x: from.x + (target.x - from.x) * e, y: from.y + (target.y - from.y) * e });
      if (t < 1) st.anim = requestAnimationFrame(step);
    })();
  }
  function zoomAt(sx, sy, factor) {
    var k2 = clamp(view.k * factor, MIN_K, MAX_K), f = k2 / view.k;
    setView({ k: k2, x: sx - (sx - view.x) * f, y: sy - (sy - view.y) * f });
  }
  function zoomCenter(factor) {
    var W = availW(), H = wrap.clientHeight, k2 = clamp(view.k * factor, MIN_K, MAX_K), f = k2 / view.k;
    goTo({ k: k2, x: W / 2 - (W / 2 - view.x) * f, y: H / 2 - (H / 2 - view.y) * f }, true);
  }
  function zoomToTable(name, instant) {
    var ids = new Set([name]);
    relsOf.get(name).forEach(function (r) { ids.add(r.child); ids.add(r.parent); });
    var r = boundsOf(Array.from(ids)), t = fitTo(r, 70, 1.1);
    if (t.k < 0.42) t = fitTo(boundsOf([name]), 90, 1.15);
    goTo(t, !instant);
  }
  function boundsOf(names) {
    var x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    names.forEach(function (n) { var p = st.pos[n]; x0 = Math.min(x0, p.x); y0 = Math.min(y0, p.y); x1 = Math.max(x1, p.x + p.w); y1 = Math.max(y1, p.y + p.h); });
    return { x: x0, y: y0, w: x1 - x0, h: y1 - y0 };
  }
  function toWorld(cx, cy) { var b = wrap.getBoundingClientRect(); return { x: (cx - b.left - view.x) / view.k, y: (cy - b.top - view.y) / view.k }; }

  /* ------------------------------------------------------------------ tooltip */
  function tipHtml(title, color, rows, note) {
    return '<div class="tip-title">' + (color ? '<i class="tip-dot" style="background:' + color + ';margin-top:0"></i>' : '') + title + '</div>' +
      rows.map(function (r) { return '<div class="tip-row"><span class="tip-k">' + r[0] + '</span><span class="tip-v">' + r[1] + '</span></div>'; }).join('') +
      (note ? '<div class="tip-note">' + note + '</div>' : '');
  }
  function showTip(html, e) { tip.innerHTML = html; tip.hidden = false; moveTip(e); }
  function moveTip(e) {
    var b = wrap.getBoundingClientRect(), x = e.clientX - b.left + 16, y = e.clientY - b.top + 16;
    var w = tip.offsetWidth, h = tip.offsetHeight;
    if (x + w > b.width - 8) x = e.clientX - b.left - w - 16;
    if (y + h > b.height - 8) y = e.clientY - b.top - h - 16;
    tip.style.left = Math.max(6, x) + 'px'; tip.style.top = Math.max(6, y) + 'px';
  }
  function hideTip() { tip.hidden = true; }
  function tableTip(t) {
    var d = domOf(t.name), outs = relsOf.get(t.name).filter(function (r) { return r.child === t.name; }).length;
    var ins = relsOf.get(t.name).filter(function (r) { return r.parent === t.name && r.child !== t.name; }).length;
    var pk = t.columns.filter(function (c) { return c.pk; }).sort(function (a, b) { return a.pk - b.pk; }).map(function (c) { return esc(c.name); }).join(', ');
    return tipHtml(esc(t.name), d.color, [
      ['Domain', esc(d.name)], ['Columns', t.columns.length], ['Rows', fmt(t.rows)], ['Primary key', pk ? '<code>' + pk + '</code>' : 'none'],
      ['References', outs + ' table' + (outs === 1 ? '' : 's')], ['Referenced by', ins + ' table' + (ins === 1 ? '' : 's')]
    ], esc(t.desc) + '<br><span style="color:#8A97A8">Click for details</span>');
  }
  function cardinalityText(r) {
    return (r.oneToOne ? 'One-to-one' : 'Many-to-one') + (r.optional ? ' (the reference is optional)' : ' (the reference is required)');
  }
  function relTip(r) {
    var checked = r.nonNull + ' value' + (r.nonNull === 1 ? '' : 's') + ' checked';
    var cols = r.cols.map(function (c) { return '<code>' + esc(r.child) + '.' + esc(c.child) + '</code> &rarr; <code>' + esc(r.parent) + '.' + esc(c.parent) + '</code>'; }).join('<br>');
    var rows = [['Columns', cols], ['Kind', r.kind === 'fk' ? 'Foreign key (enforced)' : 'Logical link (no constraint)'], ['Cardinality', cardinalityText(r)]];
    if (r.kind === 'fk') rows.push(['On delete', esc(r.onDelete)]);
    rows.push(['Data check', r.orphans ? '<span class="warn">' + r.orphans + ' orphan value(s)</span>' : '<span class="ok">' + (r.nonNull ? checked + ', none orphaned' : 'no values yet') + '</span>']);
    return tipHtml(esc(r.child) + ' &rarr; ' + esc(r.parent), relColor(r), rows, '');
  }
  function colTip(t, c) {
    var i = ci(t.name, c.name), refs = [];
    i.outs.forEach(function (r) { refs.push('&rarr; <code>' + esc(r.parent) + '.' + esc(r.parentCol) + '</code>' + (r.kind === 'logical' ? ' (logical)' : '')); });
    i.ins.forEach(function (r) { if (r.child !== t.name || r.childCol !== c.name) refs.push('&larr; <code>' + esc(r.child) + '.' + esc(r.childCol) + '</code>'); });
    var rows = [['Type', esc(c.type)], ['Null', c.notnull || c.pk ? 'NOT NULL' : 'nullable']];
    if (c.default != null) rows.push(['Default', '<code>' + esc(c.default) + '</code>']);
    if (i.pk) rows.push(['Key', 'Primary key']);
    if (i.uq) rows.push(['Unique', 'yes']);
    if (refs.length) rows.push(['Links', refs.join('<br>')]);
    return tipHtml(esc(t.name) + '.' + esc(c.name), domOf(t.name).color, rows, '');
  }

  /* ------------------------------------------------------------------ pointer interaction */
  var selRect = $('#sel-rect');
  svg.addEventListener('pointerdown', function (e) {
    if (e.button !== 0) return;
    hideTip(); closeMenus();
    var tEl = e.target.closest('.tbl');
    if (st.tool === 'select') {
      var b = wrap.getBoundingClientRect();
      st.drag = { type: 'rect', sx: e.clientX - b.left, sy: e.clientY - b.top };
      selRect.hidden = false; selRect.style.cssText = 'left:' + st.drag.sx + 'px;top:' + st.drag.sy + 'px;width:0;height:0';
    } else if (tEl) {
      var n = tEl.getAttribute('data-t'), p = st.pos[n];
      st.drag = { type: 'card', name: n, sx: e.clientX, sy: e.clientY, ox: p.x, oy: p.y, moved: false };
    } else {
      st.drag = { type: 'pan', sx: e.clientX, sy: e.clientY, vx: view.x, vy: view.y, moved: false };
    }
    try { svg.setPointerCapture(e.pointerId); } catch (err) { /* ignore */ }
  });
  svg.addEventListener('pointermove', function (e) {
    var d = st.drag;
    if (!d) { hoverAt(e); return; }
    if (d.type === 'rect') {
      var b = wrap.getBoundingClientRect(), x = e.clientX - b.left, y = e.clientY - b.top;
      selRect.style.left = Math.min(x, d.sx) + 'px'; selRect.style.top = Math.min(y, d.sy) + 'px';
      selRect.style.width = Math.abs(x - d.sx) + 'px'; selRect.style.height = Math.abs(y - d.sy) + 'px';
      return;
    }
    var dx = e.clientX - d.sx, dy = e.clientY - d.sy;
    if (!d.moved && Math.hypot(dx, dy) < 4) return;
    if (!d.moved) { d.moved = true; if (d.type === 'pan') svg.classList.add('is-panning'); else tEls.get(d.name).g.classList.add('dragging'); hideTip(); }
    if (d.type === 'pan') {
      setView({ k: view.k, x: d.vx + dx, y: d.vy + dy });
    } else {
      var p = st.pos[d.name];
      p.x = d.ox + dx / view.k; p.y = d.oy + dy / view.k;
      st.moved[d.name] = true;
      tEls.get(d.name).g.setAttribute('transform', 'translate(' + p.x + ',' + p.y + ')');
      relsOf.get(d.name).forEach(routeFast);
      refreshPanels(); S.domains.forEach(placePanel);
    }
  });
  function endDrag(e) {
    var d = st.drag; st.drag = null;
    svg.classList.remove('is-panning');
    if (!d) return;
    if (d.type === 'rect') {
      selRect.hidden = true;
      var b = wrap.getBoundingClientRect(), x = e.clientX - b.left, y = e.clientY - b.top;
      var w = Math.abs(x - d.sx), h = Math.abs(y - d.sy);
      if (w > 12 && h > 12) {
        var a = toWorld(Math.min(x, d.sx) + b.left, Math.min(y, d.sy) + b.top);
        goTo(fitTo({ x: a.x, y: a.y, w: w / view.k, h: h / view.k }, 10, MAX_K), true);
      }
      setTool('pan');
    } else if (d.type === 'card') {
      tEls.get(d.name).g.classList.remove('dragging');
      if (d.moved) { saveSaved(); rebuildRouter(); routeAll(); } else selectTable(d.name, false);
    } else if (d.type === 'pan' && !d.moved) {
      clearSelection();
    }
  }
  svg.addEventListener('pointerup', endDrag);
  svg.addEventListener('pointercancel', endDrag);
  svg.addEventListener('dblclick', function (e) {
    var tEl = e.target.closest('.tbl');
    if (tEl) { selectTable(tEl.getAttribute('data-t'), true); }
  });
  svg.addEventListener('wheel', function (e) {
    e.preventDefault();
    cancelAnimationFrame(st.anim);
    var b = wrap.getBoundingClientRect();
    var dy = e.deltaMode === 1 ? e.deltaY * 16 : e.deltaY;
    zoomAt(e.clientX - b.left, e.clientY - b.top, Math.exp(-dy * (e.ctrlKey ? 0.01 : 0.0016)));
    $('#hint').classList.add('is-gone');
  }, { passive: false });
  svg.addEventListener('pointerleave', function () { if (!st.drag) { setHover(null, null); hideTip(); } });

  function hoverAt(e) {
    var rowEl = e.target.closest('.row'), tEl = e.target.closest('.tbl'), rEl = e.target.closest('.rel');
    if (tEl) {
      var name = tEl.getAttribute('data-t'), t = tables.get(name);
      setHover(name, null);
      if (rowEl && !svg.classList.contains('lod-far')) {
        var c = t.columns.filter(function (x) { return x.name === rowEl.getAttribute('data-c'); })[0];
        if (c) {
          var own = ci(t.name, c.name).outs[0];
          if (own) setHover(null, own);                       // hovering a linked column lights up just that line and its two tables
          showTip(colTip(t, c), e); return;
        }
      }
      showTip(tableTip(t), e);
    } else if (rEl) {
      var r = rEls.get(rEl.getAttribute('data-r')).rel;
      setHover(null, r); showTip(relTip(r), e);
    } else { setHover(null, null); hideTip(); }
    if (!tip.hidden) moveTip(e);
  }
  function setHover(name, rel) {
    if (st.hover === name && st.hoverRel === rel) return;
    st.hover = name; st.hoverRel = rel; applyFocus();
  }

  /* ------------------------------------------------------------------ selection and the drawer */
  function selectTable(name, zoom) {
    st.sel = name;
    openDrawer(name);
    applyFocus();
    if (zoom) zoomToTable(name);
    try { history.replaceState(null, '', '#' + name); } catch (e) { /* file:// in some browsers */ }
  }
  function clearSelection() {
    if (!st.sel) return;
    st.sel = null; closeDrawer(); applyFocus();
    try { history.replaceState(null, '', location.pathname + location.search); } catch (e) { /* ignore */ }
  }
  function badges(c, i) {
    var h = '';
    if (i.pk) h += '<span class="bd pk">PK</span>';
    if (i.fk) h += '<span class="bd fk">FK</span>';
    if (i.lk) h += '<span class="bd lk">LK</span>';
    if (i.uq && !i.pk) h += '<span class="bd uq">UQ</span>';
    return h;
  }
  function openDrawer(name) {
    var t = tables.get(name), d = domOf(name), rels = relsOf.get(name);
    var outs = rels.filter(function (r) { return r.child === name; }), ins = rels.filter(function (r) { return r.parent === name && r.child !== name; });
    var colsHtml = t.columns.map(function (c) {
      var i = ci(name, c.name);
      var refs = i.outs.map(function (r) { return '<span class="ref ' + (r.kind === 'logical' ? 'lk' : '') + '">&rarr; ' + esc(r.parent) + '.' + esc(r.parentCol) + (r.kind === 'logical' ? ' (logical)' : '') + '</span>'; }).join('');
      return '<tr><td>' + badges(c, i) + esc(c.name) + refs + '</td><td class="ty">' + esc(c.type) + '</td><td>' + (c.notnull || c.pk ? 'NOT NULL' : 'null') + '</td><td class="ty">' + (c.default == null ? '' : esc(c.default)) + '</td></tr>';
    }).join('');
    function relItem(r, out) {
      var other = out ? r.parent : r.child;
      var cols = r.cols.map(function (c) { return out ? '<code>' + esc(c.child) + '</code> &rarr; <code>' + esc(c.parent) + '</code>' : '<code>' + esc(c.parent) + '</code> &larr; <code>' + esc(c.child) + '</code>'; }).join(', ');
      return '<button class="rel-item" data-go="' + esc(other) + '"><span class="t"><i style="background:' + domOf(other).color + '"></i>' + esc(other) + '</span>' +
        '<span class="m">' + cols + '<br>' + (r.kind === 'fk' ? 'Foreign key' : 'Logical link') + ' &middot; ' + (r.oneToOne ? '1:1' : (out ? 'many-to-one' : 'one-to-many')) +
        (r.kind === 'fk' ? ' &middot; on delete ' + esc(r.onDelete.toLowerCase()) : '') + (r.optional ? ' &middot; optional' : '') + '</span></button>';
    }
    var idxHtml = '';
    var uniq = t.uniques.filter(function (u) { return u.length; });
    if (uniq.length) idxHtml += '<div class="rel-h">Unique / primary key</div>' + uniq.map(function (u) { return '<div class="rel-item" style="cursor:default"><span class="t">' + u.map(esc).join(', ') + '</span></div>'; }).join('');
    if (t.indexes.length) idxHtml += '<div class="rel-h">Indexes</div>' + t.indexes.map(function (x) { return '<div class="rel-item" style="cursor:default"><span class="t">' + esc(x.name) + '</span><span class="m">' + (x.unique ? 'unique &middot; ' : '') + x.columns.map(function (c) { return '<code>' + esc(c) + '</code>'; }).join(', ') + '</span></div>'; }).join('');
    if (!idxHtml) idxHtml = '<div class="empty">No separate indexes. Only the primary key and unique constraints.</div>';

    drawer.innerHTML =
      '<div class="dr-head"><div class="dr-top"><h2 class="dr-title">' + esc(name) + '</h2><button class="dr-close" id="dr-close" aria-label="Close">&times;</button></div>' +
      '<span class="dr-badge" style="--c:' + d.color + '"><i></i>' + esc(d.name) + '</span>' +
      '<p class="dr-desc">' + esc(t.desc) + '</p>' +
      '<div class="dr-metrics"><div class="dr-m"><b>' + t.columns.length + '</b><span>columns</span></div><div class="dr-m"><b>' + fmt(t.rows) + '</b><span>rows</span></div>' +
      '<div class="dr-m"><b>' + outs.length + '</b><span>refs out</span></div><div class="dr-m"><b>' + ins.length + '</b><span>refs in</span></div></div></div>' +
      '<div class="dr-tabs"><button class="dr-tab is-on" data-tab="cols">Columns</button><button class="dr-tab" data-tab="rels">Relations</button><button class="dr-tab" data-tab="idx">Indexes</button><button class="dr-tab" data-tab="sql">SQL</button></div>' +
      '<div class="dr-body">' +
      '<div class="dr-pane is-on" data-pane="cols"><table class="ctable"><thead><tr><th>Column</th><th>Type</th><th>Null</th><th>Default</th></tr></thead><tbody>' + colsHtml + '</tbody></table></div>' +
      '<div class="dr-pane" data-pane="rels">' +
        '<div class="rel-h">References (this table points to)</div>' + (outs.length ? outs.map(function (r) { return relItem(r, true); }).join('') : '<div class="empty">None.</div>') +
        '<div class="rel-h">Referenced by</div>' + (ins.length ? ins.map(function (r) { return relItem(r, false); }).join('') : '<div class="empty">No other table points here.</div>') + '</div>' +
      '<div class="dr-pane" data-pane="idx">' + idxHtml + '</div>' +
      '<div class="dr-pane" data-pane="sql"><button class="copy" id="dr-copy">Copy SQL</button><pre class="sql">' + esc(t.sql) + '</pre></div></div>';
    drawer.classList.add('is-open'); drawer.setAttribute('aria-hidden', 'false');
  }
  function closeDrawer() { drawer.classList.remove('is-open'); drawer.setAttribute('aria-hidden', 'true'); }
  drawer.addEventListener('click', function (e) {
    var tab = e.target.closest('.dr-tab');
    if (tab) {
      $$('.dr-tab', drawer).forEach(function (b) { b.classList.toggle('is-on', b === tab); });
      $$('.dr-pane', drawer).forEach(function (p) { p.classList.toggle('is-on', p.getAttribute('data-pane') === tab.getAttribute('data-tab')); });
      return;
    }
    if (e.target.closest('#dr-close')) { clearSelection(); return; }
    var go = e.target.closest('[data-go]');
    if (go) { selectTable(go.getAttribute('data-go'), true); return; }
    if (e.target.closest('#dr-copy') && st.sel) {
      var btn = e.target.closest('#dr-copy');
      var done = function () { btn.textContent = 'Copied'; setTimeout(function () { btn.textContent = 'Copy SQL'; }, 1400); };
      if (navigator.clipboard) navigator.clipboard.writeText(tables.get(st.sel).sql).then(done, done); else done();
    }
  });

  /* ------------------------------------------------------------------ toolbar */
  function setTool(tool) {
    st.tool = tool;
    $('#tb-select').classList.toggle('is-active', tool === 'select');
    $('#tb-pan').classList.toggle('is-active', tool === 'pan');
    svg.classList.toggle('tool-select', tool === 'select');
  }
  function closeMenus() { $('#download-menu').classList.remove('is-open'); }
  $('#tb-zoomin').addEventListener('click', function () { zoomCenter(1.35); });
  $('#tb-zoomout').addEventListener('click', function () { zoomCenter(1 / 1.35); });
  $('#tb-fit').addEventListener('click', function () { fitView(true); });
  $('#tb-pan').addEventListener('click', function () { setTool('pan'); });
  $('#tb-select').addEventListener('click', function () { setTool(st.tool === 'select' ? 'pan' : 'select'); });
  $('#tb-reset-layout').addEventListener('click', function () {
    try { localStorage.removeItem(LS_KEY + ':keys'); localStorage.removeItem(LS_KEY + ':all'); } catch (e) { /* ignore */ }
    build(false); fitView(true);
  });
  $('#tb-full').addEventListener('click', function () {
    if (document.fullscreenElement) document.exitFullscreen(); else if (document.documentElement.requestFullscreen) document.documentElement.requestFullscreen();
  });
  $('#tb-download').addEventListener('click', function (e) { e.stopPropagation(); $('#download-menu').classList.toggle('is-open'); });
  document.addEventListener('click', function (e) { if (!e.target.closest('.tb-menu')) closeMenus(); if (!e.target.closest('.search')) closeResults(); });
  $('#download-menu').addEventListener('click', function (e) {
    var b = e.target.closest('[data-dl]');
    if (!b) return;
    closeMenus();
    var kind = b.getAttribute('data-dl');
    if (kind === 'svg') download('starapp-er-diagram.svg', new Blob([exportSvg().text], { type: 'image/svg+xml' }));
    else if (kind === 'json') download('starapp-schema.json', new Blob([JSON.stringify(S, null, 1)], { type: 'application/json' }));
    else exportPng();
  });
  function download(name, blob) {
    var a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = name;
    document.body.appendChild(a); a.click(); a.remove(); setTimeout(function () { URL.revokeObjectURL(a.href); }, 4000);
  }
  function exportSvg() {
    var b = visibleBounds(), pad = 40;
    S.relations.forEach(function (r) { if (relShown(r)) ensureRoute(r); });
    var clone = svg.cloneNode(true);
    clone.setAttribute('class', 'lines-' + linesMode); clone.removeAttribute('style');
    $('#viewport', clone).removeAttribute('transform');
    $$('.is-match, .is-focus, .is-nb, .is-sel, .is-on', clone).forEach(function (n) { n.classList.remove('is-match', 'is-focus', 'is-nb', 'is-sel', 'is-on'); });
    var w = Math.ceil(b.w + pad * 2), h = Math.ceil(b.h + pad * 2);
    clone.setAttribute('xmlns', NS);
    clone.setAttribute('viewBox', (b.x - pad) + ' ' + (b.y - pad) + ' ' + w + ' ' + h);
    clone.setAttribute('width', w); clone.setAttribute('height', h);
    var bg = svgEl('rect', { x: b.x - pad, y: b.y - pad, width: w, height: h, fill: '#FFFFFF' });
    clone.insertBefore(bg, clone.firstChild.nextSibling);
    return { text: '<?xml version="1.0" encoding="UTF-8"?>\n' + new XMLSerializer().serializeToString(clone), w: w, h: h };
  }
  function exportPng() {
    var o = exportSvg(), scale = Math.min(2, 9000 / Math.max(o.w, o.h));
    var img = new Image();
    img.onload = function () {
      var c = document.createElement('canvas'); c.width = Math.round(o.w * scale); c.height = Math.round(o.h * scale);
      var g = c.getContext('2d'); g.fillStyle = '#fff'; g.fillRect(0, 0, c.width, c.height); g.drawImage(img, 0, 0, c.width, c.height);
      c.toBlob(function (blob) { if (blob) download('starapp-er-diagram.png', blob); }, 'image/png');
    };
    img.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(o.text);
  }

  /* ------------------------------------------------------------------ legend, options, stats */
  function buildStats() {
    var c = S.counts;
    $('#stats').innerHTML = [
      [c.tables, 'tables'], [c.columns, 'columns'], [c.foreignKeys, 'foreign keys'], [c.logical, 'logical links'], [fmt(c.rows), 'rows'], [c.domains, 'domains']
    ].map(function (s) { return '<div class="stat"><b>' + s[0] + '</b>' + s[1] + '</div>'; }).join('');
    $('#gen-info').textContent = S.database + ' \u00B7 generated ' + S.generatedAt;
    $('#gen-info').title = 'Plus ' + (S.views || []).length + ' view' + ((S.views || []).length === 1 ? '' : 's') + ': ' + (S.views || []).join(', ');
  }
  function buildLegend() {
    $('#legend-domains').innerHTML = S.domains.map(function (d) {
      var n = S.tables.filter(function (t) { return t.domain === d.key; }).length;
      return '<button class="lg-item" data-d="' + d.key + '" style="--c:' + d.color + '" title="Click to show or hide ' + esc(d.name) + '"><i class="lg-mark"></i><span>' + esc(d.name) + '</span><em>' + n + '</em></button>';
    }).join('');
    $('#legend-kinds').innerHTML =
      '<button class="lg-item" data-k="fk" title="Foreign keys enforced by the database"><i class="lg-line"></i><span>Foreign key</span><em>' + S.counts.foreignKeys + '</em></button>' +
      '<button class="lg-item" data-k="logical" title="An id column that points at another table without a constraint (checked against the data)"><i class="lg-line dash"></i><span>Logical link</span><em>' + S.counts.logical + '</em></button>';
  }
  $('#legend-domains').addEventListener('click', function (e) {
    var b = e.target.closest('[data-d]'); if (!b) return;
    var k = b.getAttribute('data-d');
    if (st.hiddenDomains.has(k)) st.hiddenDomains.delete(k); else st.hiddenDomains.add(k);
    b.classList.toggle('is-off', st.hiddenDomains.has(k));
    if (st.sel && st.hiddenDomains.has(tables.get(st.sel).domain)) clearSelection();
    applyVisibility();
  });
  $('#legend-kinds').addEventListener('click', function (e) {
    var b = e.target.closest('[data-k]'); if (!b) return;
    var k = b.getAttribute('data-k'); st.kinds[k] = !st.kinds[k];
    b.classList.toggle('is-off', !st.kinds[k]); applyVisibility();
  });
  function segment(id, fn) {
    $(id).addEventListener('click', function (e) {
      var b = e.target.closest('button[data-v]'); if (!b) return;
      $$('button', $(id)).forEach(function (x) { x.classList.toggle('is-on', x === b); });
      fn(b.getAttribute('data-v'));
    });
  }
  segment('#seg-cols', function (v) { st.mode = v; build(false); fitView(false); if (st.sel) { var s = st.sel; st.sel = null; selectTable(s, false); } });
  function setLinesMode(v) {
    linesMode = v;
    svg.classList.remove('lines-smart', 'lines-all', 'lines-sel'); svg.classList.add('lines-' + v);
    routeAll();
  }
  segment('#seg-lines', setLinesMode);

  /* ------------------------------------------------------------------ search */
  var input = $('#search'), results = $('#search-results'), resItems = [], resIdx = -1;
  function runSearch(q) {
    q = q.trim().toLowerCase();
    markMatches(q);
    if (!q) { closeResults(); return; }
    var hits = [];
    S.tables.forEach(function (t) {
      var n = t.name.toLowerCase(), s = n.indexOf(q) === 0 ? 0 : (n.indexOf(q) > 0 ? 1 : (t.desc.toLowerCase().indexOf(q) >= 0 ? 3 : -1));
      if (s >= 0) hits.push({ t: t.name, c: null, score: s });
      t.columns.forEach(function (c) { if (c.name.toLowerCase().indexOf(q) >= 0) hits.push({ t: t.name, c: c.name, score: 2 }); });
    });
    hits.sort(function (a, b) { return a.score - b.score || a.t.localeCompare(b.t); });
    resItems = hits.slice(0, 14); resIdx = resItems.length ? 0 : -1;
    renderResults();
  }
  function renderResults() {
    results.classList.add('is-open');
    results.innerHTML = resItems.length ? resItems.map(function (h, i) {
      var d = domOf(h.t);
      return '<button class="sr-item' + (i === resIdx ? ' is-active' : '') + '" data-i="' + i + '"><i class="sr-dot" style="background:' + d.color + '"></i><span class="sr-name">' + esc(h.c ? h.t + '.' + h.c : h.t) + '</span><span class="sr-sub">' + (h.c ? 'column' : esc(d.name)) + '</span></button>';
    }).join('') : '<div class="sr-empty">Nothing matches.</div>';
  }
  function closeResults() { results.classList.remove('is-open'); resIdx = -1; }
  function chooseResult(i) {
    var h = resItems[i]; if (!h) return;
    closeResults(); input.blur();
    if (st.hiddenDomains.has(tables.get(h.t).domain)) { st.hiddenDomains.delete(tables.get(h.t).domain); $$('#legend-domains .lg-item').forEach(function (b) { b.classList.toggle('is-off', st.hiddenDomains.has(b.getAttribute('data-d'))); }); applyVisibility(); }
    selectTable(h.t, true);
  }
  input.addEventListener('input', function () { runSearch(input.value); });
  input.addEventListener('focus', function () { if (input.value) runSearch(input.value); });
  input.addEventListener('keydown', function (e) {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault(); if (!resItems.length) return;
      resIdx = (resIdx + (e.key === 'ArrowDown' ? 1 : -1) + resItems.length) % resItems.length; renderResults();
      var a = $('.sr-item.is-active', results); if (a && a.scrollIntoView) a.scrollIntoView({ block: 'nearest' });
    } else if (e.key === 'Enter') { e.preventDefault(); chooseResult(resIdx); }
    else if (e.key === 'Escape') { input.value = ''; markMatches(''); closeResults(); input.blur(); }
  });
  results.addEventListener('mousedown', function (e) { var b = e.target.closest('.sr-item'); if (b) { e.preventDefault(); chooseResult(+b.getAttribute('data-i')); } });

  /* ------------------------------------------------------------------ keyboard, hash, resize */
  document.addEventListener('keydown', function (e) {
    var typing = /^(INPUT|TEXTAREA|SELECT)$/.test((e.target.tagName || ''));
    if (e.key === '/' && !typing) { e.preventDefault(); input.focus(); input.select(); return; }
    if (typing) return;
    if (e.key === 'Escape') { if (st.tool === 'select') setTool('pan'); else clearSelection(); }
    else if (e.key === '+' || e.key === '=') zoomCenter(1.35);
    else if (e.key === '-' || e.key === '_') zoomCenter(1 / 1.35);
    else if (e.key === '0' || e.key.toLowerCase() === 'f') fitView(true);
  });
  function fromHash(zoom) {
    var n = decodeURIComponent((location.hash || '').replace(/^#/, ''));
    if (n && tables.has(n)) selectTable(n, zoom);
  }
  window.addEventListener('hashchange', function () { fromHash(true); });
  var rs; window.addEventListener('resize', function () { clearTimeout(rs); rs = setTimeout(function () { scheduleLod(); }, 120); });

  /* ------------------------------------------------------------------ go */
  svg.classList.add('lines-smart');
  buildStats();
  buildLegend();
  build(true);
  fitView(false);
  fromHash(false);
  if (st.sel) zoomToTable(st.sel);
  setTimeout(function () { var h = $('#hint'); if (h) h.classList.add('is-gone'); }, 9000);

  window.ER = { state: st, view: view, tables: tables, relations: S.relations, selectTable: selectTable, fitView: fitView, setView: setView, goTo: goTo, build: build, exportSvg: exportSvg, zoomToTable: zoomToTable, routing: function () { var n = 0, m = 0; rEls.forEach(function (o) { if (o.routed) { if (o.ortho) n++; else m++; } }); return { ortho: n, bezier: m }; }, rEls: rEls, layout: function () { return JSON.parse(JSON.stringify(st.pos)); } };
})();
