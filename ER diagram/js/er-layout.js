/* ER diagram layout: which columns a card shows, how tall it is, and where every card and domain panel goes. No DOM here. */
(function (global) {
  'use strict';

  var CARD_W = 330;      // width of a table card
  var HEAD_H = 38;       // header band
  var ROW_H = 21;        // one column row
  var FOOT_H = 22;       // "+ N more columns" line
  var PAD_B = 8;         // space under the last row

  var GAP_X = 56;        // between card columns inside a panel (room for 4 line lanes)
  var GAP_Y = 36;        // between cards of one column
  var PANEL_PAD = 28;    // inside a panel, around the cards
  var PANEL_HEAD = 62;   // panel title band
  var PANEL_GAP_X = 170; // between panels (the relation lines run here)
  var PANEL_GAP_Y = 150;
  var MARGIN = 80;

  /** Columns a card shows: 'keys' = primary key + every column that takes part in a relation, 'all' = every column. */
  function visibleColumns(table, mode, keySet) {
    if (mode === 'all') return { cols: table.columns.slice(), hidden: 0 };
    var cols = table.columns.filter(function (c) { return c.pk || (keySet && keySet.has(c.name)); });
    if (!cols.length) cols = table.columns.slice(0, 1);
    return { cols: cols, hidden: table.columns.length - cols.length };
  }

  function cardHeight(vis) {
    return HEAD_H + vis.cols.length * ROW_H + (vis.hidden ? FOOT_H : 0) + PAD_B;
  }

  /**
   * Positions for every card and every domain panel.
   * visFor(tableName) -> {cols, hidden}. Returns {pos: {table: {x,y,w,h}}, panels: {domain: {x,y,w,h}}}.
   */
  function computeLayout(schema, visFor) {
    var pos = {}, panels = {}, sized = {};
    var inDomain = {};
    schema.domains.forEach(function (d) {
      var cols = d.columns.map(function (c) { return c.slice(); });
      cols.flat().forEach(function (t) { inDomain[t] = true; });
      // a table of this domain that the layout hint does not list goes under the shortest column
      schema.tables.forEach(function (t) {
        if (t.domain === d.key && !cols.flat().includes(t.name)) {
          if (!cols.length) cols.push([]);
          var heights = cols.map(function (c) { return c.reduce(function (a, n) { return a + cardHeight(visFor(n)) + GAP_Y; }, 0); });
          cols[heights.indexOf(Math.min.apply(null, heights))].push(t.name);
        }
      });
      sized[d.key] = cols.filter(function (c) { return c.length; });
    });

    // size of every panel
    var box = {};
    schema.domains.forEach(function (d) {
      var cols = sized[d.key];
      var colH = cols.map(function (c) { return c.reduce(function (a, n) { return a + cardHeight(visFor(n)); }, 0) + GAP_Y * (c.length - 1); });
      box[d.key] = {
        w: PANEL_PAD * 2 + cols.length * CARD_W + Math.max(0, cols.length - 1) * GAP_X,
        h: PANEL_HEAD + PANEL_PAD * 2 + Math.max.apply(null, colH.concat([0]))
      };
    });

    // panels on the grid (row, column): every grid column is as wide as its widest panel, every row as tall as its tallest, panels centred in their cell
    var colW = {}, rowH = {};
    schema.domains.forEach(function (d) {
      var r = d.grid[0], c = d.grid[1];
      colW[c] = Math.max(colW[c] || 0, box[d.key].w);
      rowH[r] = Math.max(rowH[r] || 0, box[d.key].h);
    });
    var colX = {}, rowY = {}, cx = MARGIN, ry = MARGIN;
    Object.keys(colW).map(Number).sort(function (a, b) { return a - b; }).forEach(function (c) { colX[c] = cx; cx += colW[c] + PANEL_GAP_X; });
    Object.keys(rowH).map(Number).sort(function (a, b) { return a - b; }).forEach(function (r) { rowY[r] = ry; ry += rowH[r] + PANEL_GAP_Y; });
    schema.domains.forEach(function (d) {
      var r = d.grid[0], c = d.grid[1], w = box[d.key].w;
      panels[d.key] = { x: colX[c] + (colW[c] - w) / 2, y: rowY[r], w: w, h: box[d.key].h };
    });

    // cards inside their panel
    schema.domains.forEach(function (d) {
      var p = panels[d.key];
      sized[d.key].forEach(function (col, ci) {
        var cy = p.y + PANEL_HEAD + PANEL_PAD;
        col.forEach(function (name) {
          var h = cardHeight(visFor(name));
          pos[name] = { x: p.x + PANEL_PAD + ci * (CARD_W + GAP_X), y: cy, w: CARD_W, h: h };
          cy += h + GAP_Y;
        });
      });
    });
    return { pos: pos, panels: panels };
  }

  /** The panel rectangle that wraps the cards of a domain at their current positions. */
  function panelBounds(names, pos) {
    var x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    names.forEach(function (n) {
      var p = pos[n];
      if (!p) return;
      x0 = Math.min(x0, p.x); y0 = Math.min(y0, p.y); x1 = Math.max(x1, p.x + p.w); y1 = Math.max(y1, p.y + p.h);
    });
    if (x0 === Infinity) return null;
    return { x: x0 - PANEL_PAD, y: y0 - PANEL_PAD - PANEL_HEAD, w: x1 - x0 + PANEL_PAD * 2, h: y1 - y0 + PANEL_HEAD + PANEL_PAD * 2 };
  }

  global.ERLayout = {
    CARD_W: CARD_W, HEAD_H: HEAD_H, ROW_H: ROW_H, FOOT_H: FOOT_H, PAD_B: PAD_B, PANEL_PAD: PANEL_PAD, PANEL_HEAD: PANEL_HEAD, MARGIN: MARGIN,
    visibleColumns: visibleColumns, cardHeight: cardHeight, computeLayout: computeLayout, panelBounds: panelBounds
  };
})(window);
