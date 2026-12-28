/* GoldBook question figures: draws graphs, bar charts, tables and shapes from the
   small JSON "figure" stored with a question. No libraries — plain SVG, so it works
   on slow phones and offline-cached pages. */
(function () {
  "use strict";
  const NS = "http://www.w3.org/2000/svg";
  const INK = "#1c2333", GRID = "#e4e0d6", AXIS = "#5b6478", LINE = "#a77b3e", LINE2 = "#356b50";

  function el(name, attrs = {}, text) {
    const node = document.createElementNS(NS, name);
    Object.entries(attrs).forEach(([k, v]) => node.setAttribute(k, v));
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function svgBox(width, height, label) {
    const svg = el("svg", { viewBox: `0 0 ${width} ${height}`, role: "img", "aria-label": label || "Figure", class: "figure-svg" });
    svg.style.maxWidth = `${width}px`;
    return svg;
  }

  function ticks(axis) {
    const out = [];
    const step = axis.step || 1;
    for (let v = Math.ceil(axis.min / step) * step; v <= axis.max + 1e-9; v += step) out.push(Math.round(v * 1000) / 1000);
    return out;
  }

  function fmt(v) {
    return Math.abs(v) >= 1000 ? v.toLocaleString("en-US") : String(v);
  }

  /* ---------- coordinate charts: lines, curves, scatterplots ---------- */
  function drawChart(fig) {
    const W = 460, H = 400;
    const crossesZero = fig.x.min < 0 && fig.y.min < 0;
    const pad = crossesZero ? { l: 22, r: 18, t: fig.title ? 34 : 16, b: 22 } : { l: 64, r: 18, t: fig.title ? 34 : 16, b: 52 };
    const svg = svgBox(W, H, fig.title || "Graph");
    const pw = W - pad.l - pad.r, ph = H - pad.t - pad.b;
    const sx = (x) => pad.l + ((x - fig.x.min) / (fig.x.max - fig.x.min)) * pw;
    const sy = (y) => pad.t + ph - ((y - fig.y.min) / (fig.y.max - fig.y.min)) * ph;
    if (fig.title) svg.appendChild(el("text", { x: W / 2, y: 20, "text-anchor": "middle", class: "fig-title" }, fig.title));

    const clip = el("clipPath", { id: `clip${Math.random().toString(36).slice(2)}` });
    clip.appendChild(el("rect", { x: pad.l, y: pad.t, width: pw, height: ph }));
    svg.appendChild(clip);

    const xt = ticks(fig.x), yt = ticks(fig.y);
    xt.forEach((v) => svg.appendChild(el("line", { x1: sx(v), x2: sx(v), y1: pad.t, y2: pad.t + ph, stroke: GRID, "stroke-width": 1 })));
    yt.forEach((v) => svg.appendChild(el("line", { x1: pad.l, x2: pad.l + pw, y1: sy(v), y2: sy(v), stroke: GRID, "stroke-width": 1 })));

    const ax0 = crossesZero ? sy(0) : pad.t + ph;
    const ay0 = crossesZero ? sx(0) : pad.l;
    svg.appendChild(el("line", { x1: pad.l, x2: pad.l + pw, y1: ax0, y2: ax0, stroke: AXIS, "stroke-width": 1.6 }));
    svg.appendChild(el("line", { x1: ay0, x2: ay0, y1: pad.t, y2: pad.t + ph, stroke: AXIS, "stroke-width": 1.6 }));

    const labelEvery = (list) => (list.length > 12 ? 2 : 1);
    const ex = labelEvery(xt), ey = labelEvery(yt);
    xt.forEach((v, i) => {
      if (crossesZero && v === 0) return;
      if (i % ex) return;
      svg.appendChild(el("text", { x: sx(v), y: ax0 + 15, "text-anchor": "middle", class: "fig-tick" }, fmt(v)));
    });
    yt.forEach((v, i) => {
      if (crossesZero && v === 0) return;
      if (i % ey) return;
      svg.appendChild(el("text", { x: ay0 - 6, y: sy(v) + 4, "text-anchor": "end", class: "fig-tick" }, fmt(v)));
    });
    if (crossesZero) {
      svg.appendChild(el("text", { x: ay0 - 6, y: ax0 + 15, "text-anchor": "end", class: "fig-tick" }, "O"));
      svg.appendChild(el("text", { x: pad.l + pw - 2, y: ax0 - 7, "text-anchor": "end", class: "fig-axis-name" }, fig.x.label || "x"));
      svg.appendChild(el("text", { x: ay0 + 7, y: pad.t + 12, class: "fig-axis-name" }, fig.y.label || "y"));
    } else {
      svg.appendChild(el("text", { x: pad.l + pw / 2, y: H - 12, "text-anchor": "middle", class: "fig-axis-name" }, fig.x.label || ""));
      const yl = el("text", { x: 16, y: pad.t + ph / 2, "text-anchor": "middle", class: "fig-axis-name", transform: `rotate(-90 16 ${pad.t + ph / 2})` }, fig.y.label || "");
      svg.appendChild(yl);
    }

    const plot = el("g", { "clip-path": `url(#${clip.id})` });
    const legend = [];
    (fig.series || []).forEach((s, idx) => {
      const colour = idx === 0 || s.kind === "points" ? (s.kind === "points" ? INK : LINE) : LINE2;
      if (s.kind === "points") {
        s.points.forEach(([x, y]) => plot.appendChild(el("circle", { cx: sx(x), cy: sy(y), r: 4, fill: INK })));
        return;
      }
      const d = s.points.map(([x, y], i) => `${i ? "L" : "M"}${sx(x).toFixed(1)},${sy(y).toFixed(1)}`).join(" ");
      const attrs = { d, fill: "none", stroke: s.label === "line of best fit" ? LINE : colour, "stroke-width": 2.6, "stroke-linejoin": "round" };
      if (s.dash) attrs["stroke-dasharray"] = "8 6";
      plot.appendChild(el("path", attrs));
      if (s.label) legend.push({ text: s.label, colour: attrs.stroke, dash: s.dash });
    });
    svg.appendChild(plot);

    (fig.marks || []).forEach((m) => {
      svg.appendChild(el("circle", { cx: sx(m.x), cy: sy(m.y), r: 4.5, fill: "#fffefb", stroke: INK, "stroke-width": 2 }));
      if (m.label) {
        const right = sx(m.x) < pad.l + pw - 70;
        svg.appendChild(el("text", { x: sx(m.x) + (right ? 8 : -8), y: sy(m.y) - 8, "text-anchor": right ? "start" : "end", class: "fig-mark" }, m.label));
      }
    });

    const wrap = document.createElement("div");
    wrap.appendChild(svg);
    if (legend.length) {
      const keys = document.createElement("div");
      keys.className = "fig-legend";
      legend.forEach((item) => {
        const k = document.createElement("span");
        const swatch = document.createElement("i");
        swatch.style.borderTop = `3px ${item.dash ? "dashed" : "solid"} ${item.colour}`;
        k.append(swatch, document.createTextNode(item.text));
        keys.appendChild(k);
      });
      wrap.appendChild(keys);
    }
    return wrap;
  }

  /* ---------- bar charts ---------- */
  function drawBar(fig) {
    const W = 460, H = 330, pad = { l: 64, r: 14, t: fig.title ? 34 : 14, b: 52 };
    const svg = svgBox(W, H, fig.title || "Bar graph");
    const pw = W - pad.l - pad.r, ph = H - pad.t - pad.b;
    const sy = (y) => pad.t + ph - ((y - fig.y.min) / (fig.y.max - fig.y.min)) * ph;
    if (fig.title) svg.appendChild(el("text", { x: W / 2, y: 20, "text-anchor": "middle", class: "fig-title" }, fig.title));
    ticks(fig.y).forEach((v) => {
      svg.appendChild(el("line", { x1: pad.l, x2: pad.l + pw, y1: sy(v), y2: sy(v), stroke: GRID }));
      svg.appendChild(el("text", { x: pad.l - 6, y: sy(v) + 4, "text-anchor": "end", class: "fig-tick" }, fmt(v)));
    });
    const n = fig.categories.length, slot = pw / n, bw = Math.min(56, slot * 0.6);
    fig.categories.forEach((c, i) => {
      const x = pad.l + slot * i + (slot - bw) / 2, v = fig.values[i];
      svg.appendChild(el("rect", { x, y: sy(v), width: bw, height: sy(fig.y.min) - sy(v), fill: LINE, rx: 2 }));
      svg.appendChild(el("text", { x: x + bw / 2, y: pad.t + ph + 16, "text-anchor": "middle", class: "fig-tick" }, c));
    });
    svg.appendChild(el("line", { x1: pad.l, x2: pad.l + pw, y1: sy(fig.y.min), y2: sy(fig.y.min), stroke: AXIS, "stroke-width": 1.6 }));
    svg.appendChild(el("line", { x1: pad.l, x2: pad.l, y1: pad.t, y2: pad.t + ph, stroke: AXIS, "stroke-width": 1.6 }));
    svg.appendChild(el("text", { x: pad.l + pw / 2, y: H - 10, "text-anchor": "middle", class: "fig-axis-name" }, fig.x_label || ""));
    svg.appendChild(el("text", { x: 16, y: pad.t + ph / 2, "text-anchor": "middle", class: "fig-axis-name", transform: `rotate(-90 16 ${pad.t + ph / 2})` }, fig.y.label || ""));
    return svg;
  }

  /* ---------- tables ---------- */
  function drawTable(fig) {
    const wrap = document.createElement("div");
    wrap.className = "fig-table-wrap";
    const table = document.createElement("table");
    table.className = "fig-table";
    if (fig.title) {
      const cap = document.createElement("caption");
      cap.textContent = fig.title;
      table.appendChild(cap);
    }
    const thead = document.createElement("thead"), hr = document.createElement("tr");
    (fig.columns || []).forEach((c) => { const th = document.createElement("th"); th.scope = "col"; th.textContent = c; hr.appendChild(th); });
    thead.appendChild(hr);
    const tbody = document.createElement("tbody");
    (fig.rows || []).forEach((row) => {
      const tr = document.createElement("tr");
      row.forEach((cell, i) => {
        const td = document.createElement(i === 0 ? "th" : "td");
        if (i === 0) td.scope = "row";
        td.textContent = cell;
        tr.appendChild(td);
      });
      tbody.appendChild(tr);
    });
    table.append(thead, tbody);
    wrap.appendChild(table);
    if (fig.note) {
      const note = document.createElement("p");
      note.className = "fig-note";
      note.textContent = fig.note;
      wrap.appendChild(note);
    }
    return wrap;
  }

  /* ---------- geometry shapes ---------- */
  function drawShape(fig) {
    const pts = [];
    (fig.polygon || []).forEach((p) => pts.push(p));
    (fig.labels || []).forEach((l) => pts.push(l.at));
    if (fig.circle) { const c = fig.circle; pts.push([c.cx - c.r, c.cy - c.r], [c.cx + c.r, c.cy + c.r]); }
    const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]);
    const minX = Math.min(...xs) - 0.6, maxX = Math.max(...xs) + 0.6, minY = Math.min(...ys) - 0.6, maxY = Math.max(...ys) + 0.6;
    const scale = Math.min(380 / (maxX - minX), 300 / (maxY - minY));
    const W = Math.round((maxX - minX) * scale), H = Math.round((maxY - minY) * scale);
    const sx = (x) => (x - minX) * scale, sy = (y) => H - (y - minY) * scale;
    const svg = svgBox(W, H, "Diagram");
    if (fig.circle) {
      const c = fig.circle;
      svg.appendChild(el("circle", { cx: sx(c.cx), cy: sy(c.cy), r: c.r * scale, fill: "rgba(167,123,62,0.08)", stroke: INK, "stroke-width": 2.2 }));
    }
    if (fig.polygon) {
      svg.appendChild(el("polygon", { points: fig.polygon.map(([x, y]) => `${sx(x)},${sy(y)}`).join(" "), fill: "rgba(167,123,62,0.08)", stroke: INK, "stroke-width": 2.2, "stroke-linejoin": "round" }));
    }
    if (fig.right_angle) {
      const [x, y] = fig.right_angle, s = 14;
      svg.appendChild(el("path", { d: `M${sx(x) - s},${sy(y)} L${sx(x) - s},${sy(y) - s} L${sx(x)},${sy(y) - s}`, fill: "none", stroke: INK, "stroke-width": 1.5 }));
    }
    if (fig.segment) {
      const [[x1, y1], [x2, y2]] = fig.segment;
      svg.appendChild(el("line", { x1: sx(x1), y1: sy(y1), x2: sx(x2), y2: sy(y2), stroke: LINE, "stroke-width": 2.4 }));
    }
    if (fig.dot) {
      svg.appendChild(el("circle", { cx: sx(fig.dot[0]), cy: sy(fig.dot[1]), r: 3.5, fill: INK }));
      svg.appendChild(el("text", { x: sx(fig.dot[0]) - 6, y: sy(fig.dot[1]) + 16, "text-anchor": "end", class: "fig-mark" }, "O"));
    }
    (fig.labels || []).forEach((l) => svg.appendChild(el("text", { x: sx(l.at[0]), y: sy(l.at[1]) + 5, "text-anchor": "middle", class: "fig-shape-label" }, l.text)));
    const note = document.createElement("p");
    note.className = "fig-note";
    note.textContent = "Note: Figure not drawn to scale.";
    const wrap = document.createElement("div");
    wrap.append(svg, note);
    return wrap;
  }

  function render(figure) {
    if (!figure || typeof figure !== "object") return null;
    const box = document.createElement("figure");
    box.className = `question-figure fig-${figure.type}`;
    let body = null;
    try {
      if (figure.type === "chart") body = drawChart(figure);
      else if (figure.type === "bar") body = drawBar(figure);
      else if (figure.type === "table") body = drawTable(figure);
      else if (figure.type === "shape") body = drawShape(figure);
    } catch (err) {
      console.error("Could not draw figure", err);
    }
    if (!body) return null;
    box.appendChild(body);
    return box;
  }

  /* Put the figure for `question` into the card that holds `anchor`, just after the passage. */
  function attach(anchor, question) {
    const card = anchor?.closest?.(".question-card") || anchor?.parentElement;
    if (!card) return;
    card.querySelectorAll(":scope .question-figure").forEach((n) => n.remove());
    const node = render(question?.figure);
    if (!node) return;
    const passage = card.querySelector(".question-passage");
    if (passage) passage.insertAdjacentElement("afterend", node);
    else card.insertBefore(node, card.firstChild);
  }

  window.GoldBookFigures = { render, attach };
})();
