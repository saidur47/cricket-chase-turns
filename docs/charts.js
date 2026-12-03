"use strict";
const phaseNames = ["Powerplay", "Middle", "Death"];
const eventNames = [
  "Start",
  "Dot",
  "Runs",
  "Four",
  "Six",
  "Wicket",
  "Extras",
  "Other",
];
const eventColors = {
  Dot: "#86928b",
  Runs: "#56b4e9",
  Four: "#0072b2",
  Six: "#d77c00",
  Wicket: "#9a426d",
  Extras: "#008369",
  Other: "#524973",
  "Finishing ball": "#253d32",
  "Whole over": "#0072b2",
  "Big over": "#d77c00",
  "Dot-ball sequence": "#008369",
  "Three-ball sequence": "#9a426d",
};
const modelColors = { m1: "#536d5d", m2: "#c16324", m3: "#0072b2" };
const modelNames = {
  constant: "Constant",
  m1: "M1 · State logistic",
  m2: "M2 · Team + context",
  m3: "M3 · Team + players",
};
const phaseShapes = [d3.symbolCircle, d3.symbolSquare, d3.symbolTriangle];
const byId = (id) => document.getElementById(id);
const number = (value) => Number(value).toLocaleString("en-US");
const pct = (value) => (100 * value).toFixed(1) + "%";
const signed = (v, d = 1) =>
  (v > 0 ? "+" : v < 0 ? "−" : "") + Math.abs(v).toFixed(d);
const blue = "#0072b2";
const fontColor = "#2a4736";
const game = {
  format: "t20",
  token: 0,
  matchToken: 0,
  selected: 0,
  highlight: "",
  filter: null,
  records: [],
  data: null,
  match: null,
  global: null,
  comp: null,
};
function node(tag, text, cls) {
  const el = document.createElement(tag);
  if (text !== undefined) el.textContent = text;
  if (cls) el.className = cls;
  return el;
}
function chart(id, height) {
  const host = byId(id);
  host.replaceChildren();
  const width = Math.max(250, Math.round(host.getBoundingClientRect().width));
  const svg = d3
    .select(host)
    .append("svg")
    .attr("viewBox", [0, 0, width, height])
    .attr("width", width)
    .attr("height", height);
  return { host, svg, width, height };
}
function axis(svg, scale, axisType, x, y, ticks, format) {
  let a = axisType(scale).ticks(ticks).tickSizeOuter(0);
  if (format) a = a.tickFormat(format);
  return svg
    .append("g")
    .attr("transform", "translate(" + x + "," + y + ")")
    .call(a);
}
function label(svg, x, y, text, anchor = "middle", cls = "axis-title") {
  return svg
    .append("text")
    .attr("x", x)
    .attr("y", y)
    .attr("text-anchor", anchor)
    .attr("class", cls)
    .text(text);
}
function ytitle(svg, x, y, text) {
  return label(svg, 0, 0, text).attr(
    "transform",
    "translate(" + x + "," + y + ") rotate(-90)",
  );
}
function tip(e, text) {
  const el = byId("tooltip");
  el.textContent = text;
  el.hidden = false;
  const box = el.getBoundingClientRect();
  el.style.left =
    Math.max(4, Math.min(window.innerWidth - box.width - 7, e.clientX + 12)) +
    "px";
  el.style.top =
    Math.max(4, Math.min(window.innerHeight - box.height - 7, e.clientY + 15)) +
    "px";
}
function untip() {
  byId("tooltip").hidden = true;
}
function legend(id, pairs) {
  const host = byId(id);
  host.replaceChildren();
  for (const [name, color] of pairs) {
    const el = node("span"),
      dot = node(name === "Wicket" ? "b" : "i", name === "Wicket" ? "×" : "");
    dot.style.setProperty("--c", color);
    dot.style.color = color;
    el.append(dot, document.createTextNode(name));
    host.append(el);
  }
}
function drawTrajectory() {
  if (!game.match) return;
  const d = game.match.rows,
    N = game.format === "t20" ? 120 : 300;
  const { svg, width: w } = chart("trajectory", 207);
  const l = w < 450 ? 43 : 64,
    r = w - 15,
    t = 25,
    b = 115,
    strip = 140,
    ax = 159;
  const x = d3.scaleLinear().domain([0, N]).range([l, r]),
    y = d3.scaleLinear().domain([0, 1]).range([b, t]);
  const edges = game.format === "t20" ? [0, 36, 90, 120] : [0, 60, 240, 300];
  for (let i = 0; i < 3; i++) {
    svg
      .append("rect")
      .attr("x", x(edges[i]))
      .attr("y", t - 3)
      .attr("width", x(edges[i + 1]) - x(edges[i]))
      .attr("height", b - t + 5)
      .attr("fill", ["#f1f5ea", "#f8f9f5", "#eaf0e6"][i]);
    label(svg, (x(edges[i]) + x(edges[i + 1])) / 2, 15, phaseNames[i]);
  }
  const yt = d3
    .axisLeft(y)
    .tickValues([0, 0.25, 0.5, 0.75, 1])
    .tickFormat(d3.format(".0%"))
    .tickSize(0)
    .tickPadding(6);
  svg
    .append("g")
    .attr("transform", "translate(" + l + ",0)")
    .call(yt)
    .select(".domain")
    .remove();
  svg
    .append("line")
    .attr("x1", l)
    .attr("x2", r)
    .attr("y1", y(0.5))
    .attr("y2", y(0.5))
    .attr("stroke", "#93a89a")
    .attr("stroke-dasharray", "4 4");
  axis(svg, x, d3.axisBottom, 0, ax, w < 500 ? 5 : 10, d3.format("d"));
  label(svg, (l + r) / 2, 201, "Legal balls bowled");
  label(svg, l, 187, "Before ball 1", "start").style("font-size", "11px");
  svg.append("circle").attr("cx", l).attr("cy", y(d[0].p)).attr("r", 3.5)
    .attr("fill", "#fff").attr("stroke", blue).attr("stroke-width", 1.5);
  if (w > 480) ytitle(svg, 15, (t + b) / 2, "Win probability");
  svg.append("path").datum(d)
    .attr("class", "context-curve")
    .attr("d", d3.line().curve(d3.curveStepAfter).x((s) => x(s.legal)).y((s) => y(s.p2)))
    .attr("fill", "none").attr("stroke", modelColors.m2)
    .attr("stroke-width", 2).attr("stroke-dasharray", "6 3");
  const line = d3
    .line()
    .curve(d3.curveStepAfter)
    .x((s) => x(s.legal))
    .y((s) => y(s.p));
  svg
    .append("path")
    .datum(d)
    .attr("class", "player-curve")
    .attr("d", line)
    .attr("fill", "none")
    .attr("stroke", blue)
    .attr("stroke-width", 2.5)
    .attr("stroke-linejoin", "round");
  const last = d[d.length - 1];
  svg
    .append("circle")
    .attr("cx", x(last.legal))
    .attr("cy", y(last.p))
    .attr("r", 4.4)
    .attr("fill", fontColor);
  if (w > 650) {
    const rightLabel = x(last.legal) > r - 130;
    label(
      svg,
      x(last.legal) + (rightLabel ? -9 : 9),
      y(last.p) + (last.p ? 15 : -8),
      last.p ? "Chase won (100%)" : "Chase lost (0%)",
      rightLabel ? "end" : "start",
    ).style("font-size", "12px");
  }
  const group = svg.append("g");
  const ranked = game.match.ranked;
  const occupied = [];
  for (let k = 0; k < ranked.length; k++) {
    const u = ranked[k],
      px = x(u.legal),
      py = y(u.p);
    const text =
      w < 600
        ? String(k + 1)
        : u.label + " · " + u.ball + " · " + signed(u.dp, 0) + " pp";
    const tw = w < 600 ? 19 : text.length * 6.3 + 11;
    let lx = Math.min(r - tw, Math.max(l + 2, px - tw / 2)),
      ly = null;
    const options =
      py < (t + b) / 2
        ? [py + 24, py + 46, py - 12, b - 5, t + 14]
        : [py - 12, py - 36, py + 25, t + 15, b - 9];
    for (const trial of options) {
      const cy = Math.max(t + 14, Math.min(b - 4, trial));
      if (
        !occupied.some(
          (o) =>
            lx < o.x + o.w + 3 && lx + tw > o.x - 3 && Math.abs(cy - o.y) < 18,
        )
      ) {
        ly = cy;
        break;
      }
    }
    if (ly === null) continue;
    occupied.push({ x: lx, y: ly, w: tw });
    group
      .append("line")
      .attr("x1", px)
      .attr("y1", py)
      .attr("x2", Math.max(lx + 2, Math.min(lx + tw - 2, px)))
      .attr("y2", ly - 3)
      .attr("stroke", "#648474");
    group
      .append("rect")
      .attr("x", lx)
      .attr("y", ly - 13)
      .attr("width", tw)
      .attr("height", 17)
      .attr("rx", 3)
      .attr("fill", "#fffffc")
      .attr("stroke", "#d1dbcd");
    label(group, lx + tw / 2, ly, text).style("fill", "#344f40");
    group
      .append("circle")
      .attr("cx", px)
      .attr("cy", py)
      .attr("r", 3.3)
      .attr("fill", eventColors[u.label] || fontColor);
  }
  const marks = svg
    .append("g")
    .selectAll("path")
    .data(d.slice(1))
    .join("path")
    .attr("transform", (u) => "translate(" + x(u.sx) + "," + strip + ")")
    .attr("d", (u) =>
      u.event === 5
        ? "M-3,-3L3,3M-3,3L3,-3"
        : d3.symbol(d3.symbolCircle, w < 450 ? 10 : N === 300 ? 11 : 21)(),
    )
    .attr("stroke", (u) => (u.event === 5 ? eventColors.Wicket : "none"))
    .attr("stroke-width", 2)
    .attr("fill", (u) => (u.event === 5 ? "none" : eventColors[u.label]));
  if (w > 480) label(svg, l - 8, strip + 4, "Balls", "end");
  const highlights = svg.append("g");
  function highlight() {
    const chosen = game.highlight
      ? d.slice(1).filter((u) => game.match.filters[game.highlight].has(u.i))
      : [];
    highlights
      .selectAll("circle")
      .data(chosen)
      .join("circle")
      .attr("cx", (u) => x(u.legal))
      .attr("cy", (u) => y(u.p))
      .attr("r", 3.4)
      .attr("fill", (u) => eventColors[u.label])
      .attr("stroke", "white")
      .attr("stroke-width", 0.8);
    marks.attr("opacity", (u) =>
      game.highlight && !game.match.filters[game.highlight].has(u.i) ? 0.12 : 1,
    );
  }
  highlight();
  const cross = svg
    .append("line")
    .attr("y1", t)
    .attr("y2", strip + 6)
    .attr("stroke", "#264d3a")
    .attr("stroke-dasharray", "2 3");
  const point = svg
    .append("circle")
    .attr("r", 4.5)
    .attr("fill", "white")
    .attr("stroke", blue)
    .attr("stroke-width", 2);
  const contextPoint = svg.append("circle").attr("r", 3.8).attr("fill", "white")
    .attr("stroke", modelColors.m2).attr("stroke-width", 2);
  const ring = svg
    .append("circle")
    .attr("r", 5)
    .attr("fill", "none")
    .attr("stroke", fontColor);
  game.chartSelect = (i) => {
    const u = d[i];
    cross.attr("x1", x(u.legal)).attr("x2", x(u.legal));
    point.attr("cx", x(u.legal)).attr("cy", y(u.p));
    contextPoint.attr("cx", x(u.legal)).attr("cy", y(u.p2));
    ring.attr("cx", x(u.sx)).attr("cy", strip);
  };
  game.highlightStrip = highlight;
  const overlay = svg
    .append("rect")
    .attr("x", l)
    .attr("y", t)
    .attr("width", r - l)
    .attr("height", ax - t)
    .attr("fill", "transparent");
  overlay
    .on("pointermove click", function (e) {
      const [mx] = d3.pointer(e, this);
      const i = d3
        .bisector((u) => u.sx)
        .center(d, Math.min(last.sx, x.invert(mx)));
      selectDelivery(i, true);
      const u = d[i];
      tip(
        e,
        u.ball +
          " · " +
          u.label +
          " · " +
          u.score +
          "/" +
          (10 - u.wk) +
          " · " +
          u.need +
          " off " +
          (N - u.legal) +
          " · " +
          "M2 " + pct(u.p2) + " · M3 " + pct(u.p3) + " · gap " + signed(100 * (u.p3 - u.p2)) + " pp · swing " +
          " (" +
          signed(u.dp) +
          " pp) · " +
          batterText(u),
      );
    })
    .on("pointerleave", untip);
}
const heatColors = d3
  .scaleLinear()
  .domain([0, 0.33, 0.66, 1])
  .range(["#f6f9e8", "#a8d9c8", "#3c94ad", "#113b73"])
  .interpolate(d3.interpolateRgb)
  .clamp(true);
function drawHeat() {
  if (!game.data) return;
  const h = game.data.heat,
    wickets = Number(byId("wickets").value),
    values = h.decoded[wickets];
  const { host, svg, width: w } = chart("heat", 180);
  const l = 50,
    r = w - 15,
    t = 8,
    b = 137;
  const x = d3.scaleLinear().domain([0, h.max_balls]).range([l, r]),
    y = d3.scaleLinear().domain([0, h.max_runs]).range([b, t]);
  const c = node("canvas", undefined, "heatcanvas");
  c.width = h.nb;
  c.height = h.nr;
  const ctx = c.getContext("2d");
  const img = ctx.createImageData(h.nb, h.nr);
  if (!h.palette)
    h.palette = Array.from({ length: 1001 }, (_, i) =>
      d3.rgb(heatColors(i / 1000)),
    );
  for (let j = 0; j < h.nr; j++)
    for (let k = 0; k < h.nb; k++) {
      const q = h.palette[values[j * h.nb + k]],
        n = ((h.nr - 1 - j) * h.nb + k) * 4;
      img.data[n] = q.r;
      img.data[n + 1] = q.g;
      img.data[n + 2] = q.b;
      img.data[n + 3] = 255;
    }
  ctx.putImageData(img, 0, 0);
  c.style.left = l + "px";
  c.style.top = t + "px";
  c.style.width = r - l + "px";
  c.style.height = b - t + "px";
  host.prepend(c);
  svg.style("position", "relative");
  axis(svg, x, d3.axisBottom, 0, b, 6);
  axis(svg, y, d3.axisLeft, l, 0, 5);
  label(svg, (l + r) / 2, 175, "Legal balls left");
  ytitle(svg, 14, (b + t) / 2, "Runs needed");
  const marks = svg.append("g");
  game.heatMarker = () => {
    marks.selectAll("*").remove();
    if (!game.match) return;
    const u = game.match.rows[game.selected],
      left = h.max_balls - u.legal;
    if (u.wk !== wickets || u.need > h.max_runs) return;
    marks
      .append("circle")
      .attr("cx", x(left))
      .attr("cy", y(u.need))
      .attr("r", 7)
      .attr("fill", "#fff")
      .attr("stroke", "#143c32")
      .attr("stroke-width", 2);
    marks
      .append("circle")
      .attr("cx", x(left))
      .attr("cy", y(u.need))
      .attr("r", 2.7)
      .attr("fill", "#e69f00");
  };
  svg
    .append("rect")
    .attr("x", l)
    .attr("y", t)
    .attr("width", r - l)
    .attr("height", b - t)
    .attr("fill", "transparent")
    .on("pointermove click", function (e) {
      const [mx, my] = d3.pointer(e, this);
      const k = Math.max(
        0,
        Math.min(h.nb - 1, Math.round(x.invert(mx) / h.balls_step)),
      );
      const j = Math.max(
        0,
        Math.min(h.nr - 1, Math.round(y.invert(my) / h.runs_step)),
      );
      const msg =
        "Needs " +
        j * h.runs_step +
        " off " +
        k * h.balls_step +
        " with " +
        wickets +
        " wickets: " +
        pct(values[j * h.nb + k] / 1000) +
        ".";
      byId("heatread").textContent = msg;
      tip(e, msg);
    })
    .on("pointerleave", untip);
  game.heatMarker();
}
function drawScatter() {
  if (!game.data) return;
  const sp = byId("eventgroup").value === "span";
  const shared = game.data.turn;
  const kinds = shared.events.slice(sp ? 8 : 0, sp ? 12 : 8);
  const data = shared.stats.filter(
    (u) => kinds.includes(u.event) && u.band === byId("pressure").value && u.count >= 30,
  );
  const { svg, width: w } = chart("scatter", 180),
    l = 60,
    r = w - 16,
    t = 11,
    b = 137;
  if (!data.length) {
    label(svg, w / 2, 80, "No groups with at least 30 events.");
    byId("scatlegend").replaceChildren();
    byId("scatterread").textContent = "Choose another event group or pressure band.";
    return;
  }
  const ext = d3.extent(data, (u) => u.median);
  const low = Math.min(-1, ext[0]),
    high = Math.max(1, ext[1]);
  const gap = (high - low) * 0.09;
  const x = d3
    .scaleLinear()
    .domain([low - gap, high + gap])
    .nice()
    .range([l, r]);
  const y = d3
    .scaleLog()
    .domain([
      d3.min(data, (u) => u.count) * 0.78,
      d3.max(data, (u) => u.count) * 1.35,
    ])
    .range([b, t]);
  axis(svg, x, d3.axisBottom, 0, b, 6);
  const powers = y
    .ticks()
    .filter((v) =>
      [1, 2, 5].includes(Math.round(v / 10 ** Math.floor(Math.log10(v)))),
    );
  svg
    .append("g")
    .attr("transform", "translate(" + l + ",0)")
    .call(
      d3
        .axisLeft(y)
        .tickValues(powers)
        .tickFormat(d3.format("~s"))
        .tickSizeOuter(0),
    );
  svg
    .append("line")
    .attr("x1", x(0))
    .attr("x2", x(0))
    .attr("y1", t)
    .attr("y2", b)
    .attr("stroke", "#71917e")
    .attr("stroke-dasharray", "4 3");
  label(svg, (l + r) / 2, 175, "Median swing (pp)");
  ytitle(svg, 14, (t + b) / 2, "Events (log scale)");
  function describe(u) {
    return (
      u.event +
      " · " +
      u.phase +
      " · " +
      number(u.count) +
      " events · median " +
      signed(u.median) +
      " pp · IQR " +
      signed(u.q1) +
      " to " +
      signed(u.q3) +
      " pp · 90th |swing| " +
      u.p90abs.toFixed(1) +
      " pp" +
      (u.lo != null ? " · 95% match-bootstrap interval for median " + signed(u.lo) + " to " + signed(u.hi) + " pp" : "") + "."
    );
  }
  svg
    .selectAll(".glyph")
    .data(data)
    .join("path")
    .attr("class", "glyph inspectdot")
    .attr("tabindex", 0)
    .attr("role", "button")
    .attr("aria-label", describe)
    .attr("d", (u) => d3.symbol(phaseShapes[phaseNames.indexOf(u.phase)], 76)())
    .attr(
      "transform",
      (u) => "translate(" + x(u.median) + "," + y(u.count) + ")",
    )
    .attr("fill", (u) => eventColors[u.event])
    .attr("stroke", "#fff")
    .attr("stroke-width", 1.2)
    .on("pointermove", (e, u) => {
      byId("scatterread").textContent = describe(u);
      tip(e, describe(u));
    })
    .on("pointerleave", untip)
    .on("focus", (e, u) => {
      byId("scatterread").textContent = describe(u);
    })
    .on("click", (e, u) => applyEvent(u))
    .on("keydown", (e, u) => {
      if (["Enter", " "].includes(e.key)) {
        e.preventDefault();
        applyEvent(u);
      }
    });
  const used = kinds.filter((k) => data.some((u) => u.event === k));
  legend(
    "scatlegend",
    (sp ? used : used.filter((k) => k === "Finishing ball")).map((k) => [k === "Finishing ball" ? "Finish" : k, eventColors[k]]),
  );
  const phases = node("span", "● Powerplay  ■ Middle  ▲ Death", "phasekey");
  byId("scatlegend").append(phases);
  byId("scatterread").textContent =
    "Select a shape to find chases; hover for counts and swings. Groups need ≥30 events.";
}
function drawCal() {
  if (!game.data) return;
  const { svg, width: w } = chart("calibration", 115),
    l = 54,
    r = w - 16,
    t = 10,
    b = 74;
  const x = d3.scaleLinear([0, 1], [l, r]),
    y = d3.scaleLinear([0, 1], [b, t]);
  axis(svg, x, d3.axisBottom, 0, b, 5, d3.format(".0%"));
  axis(svg, y, d3.axisLeft, l, 0, 2, d3.format(".0%"));
  label(svg, (l + r) / 2, 112, "Predicted win probability");
  ytitle(svg, 14, (t + b) / 2, "Observed win rate");
  svg
    .append("line")
    .attr("x1", l)
    .attr("x2", r)
    .attr("y1", b)
    .attr("y2", t)
    .attr("stroke", "#899b8e")
    .attr("stroke-dasharray", "5 4");
  const sizes = d3
    .scaleSqrt()
    .domain([0, d3.max(Object.values(game.data.cal).flat(), (a) => a.count)])
    .range([2, 6.7]);
  for (const [m, bins] of Object.entries(game.data.cal)) {
    const use = bins.filter((a) => a.count);
    svg
      .append("path")
      .datum(use)
      .attr(
        "d",
        d3
          .line()
          .x((a) => x(a.predicted))
          .y((a) => y(a.observed)),
      )
      .attr("fill", "none")
      .attr("stroke", modelColors[m])
      .attr("stroke-width", 1.6);
    svg
      .append("g")
      .selectAll("circle")
      .data(use)
      .join("circle")
      .attr("cx", (a) => x(a.predicted))
      .attr("cy", (a) => y(a.observed))
      .attr("r", (a) => sizes(a.count))
      .attr("fill", modelColors[m])
      .attr("fill-opacity", 0.74)
      .on("pointermove", (e, a) =>
        tip(
          e,
          modelNames[m] +
            " · " +
            number(a.count) +
            " states · " +
            pct(a.predicted) +
            " predicted · " +
            pct(a.observed) +
            " observed",
        ),
      )
      .on("pointerleave", untip);
  }
  legend(
    "callegend",
    Object.keys(modelColors).map((m) => [m.toUpperCase(), modelColors[m]]),
  );
  byId("callegend").append(
    node(
      "span",
      "Dashed: perfect calibration",
    ),
  );
}
function drawCompare() {
  if (!game.comp) return;
  const host = byId("comparecharts");
  host.replaceChildren();
  for (const [f, v] of Object.entries(game.comp)) {
    const sub = node("div");
    sub.append(node("h3", f === "t20" ? "T20" : "One-day"));
    const place = node("div", undefined, "chart");
    place.id = "avg-" + f;
    sub.append(place);
    host.append(sub);
    const { svg, width: w } = chart(place.id, 100),
      l = 50,
      r = w - 15,
      t = 10,
      b = 65;
    const x = d3.scaleLinear([0, 1], [l, r]),
      y = d3.scaleLinear([0, 1], [b, t]);
    axis(svg, x, d3.axisBottom, 0, b, 5, d3.format(".0%"));
    axis(svg, y, d3.axisLeft, l, 0, 2, d3.format(".0%"));
    label(svg, (l + r) / 2, 97, "Scheduled balls used");

    v.curves.forEach((arr, i) =>
      svg
        .append("path")
        .datum(arr)
        .attr(
          "d",
          d3
            .line()
            .x((p, j) => x(j / v.balls))
            .y((p) => y(p)),
        )
        .attr("fill", "none")
        .attr("stroke", i ? blue : "#a34c28")
        .attr("stroke-width", 2.1),
    );
  }
}

function drawPhaseComparison() {
  if (!game.phases) return;
  const mode = byId("phase-metric").value;
  const key = {loss: "delta_log_loss", brier: "delta_brier", gap: "mean_abs_delta_pp"}[mode];
  const gap = mode === "gap";
  const rows = Object.entries(game.phases).flatMap(([format, data]) =>
    data.rows.filter((r) => r.phase !== "All").map((r) => ({...r, format})));
  const {svg, width: w} = chart("phase-chart", 169);
  const l = 86, r = w - 52, bottom = 141;
  let lo = Math.min(0, d3.min(rows, (d) => d[key + "_lo"]));
  let hi = Math.max(0, d3.max(rows, (d) => d[key + "_hi"]));
  const pad = Math.max((hi - lo) * .12, gap ? .1 : .001);
  const x = d3.scaleLinear().domain([gap ? 0 : lo - pad, hi + pad]).nice().range([l, r]);
  byId("phase-guide").textContent = gap
    ? "Larger = more disagreement. This does not measure accuracy."
    : "Below zero favors M3; above zero favors M2.";
  svg.append("rect").attr("x", l).attr("y", 14).attr("width", Math.max(0, x(0) - l))
    .attr("height", bottom - 14).attr("fill", "#eff5ed");
  svg.append("line").attr("x1", x(0)).attr("x2", x(0)).attr("y1", 14).attr("y2", bottom)
    .attr("stroke", "#7c9286").attr("stroke-dasharray", "3 3");
  function describe(d) {
    return (d.format === "t20" ? "T20" : "One-day") + " · " + d.phase + " (overs " + d.overs + "): " +
      (gap ? "mean absolute gap " : "M3 − M2 " + (mode === "loss" ? "log loss " : "Brier ")) +
      signed(d[key], gap ? 2 : 4) + (gap ? " pp" : "") +
      "; 95% interval [" + signed(d[key + "_lo"], gap ? 2 : 4) + ", " + signed(d[key + "_hi"], gap ? 2 : 4) +
      "]; " + number(d.matches) + " matches, " + number(d.states) + " states. Mean forecast gap " + d.mean_abs_delta_pp.toFixed(2) + " pp.";
  }
  ["t20", "oneday"].forEach((f, group) => {
    const y0 = 12 + group * 68;
    label(svg, 2, y0, f === "t20" ? "T20" : "One-day", "start")
      .style("font-weight", "700").style("fill", f === game.format ? "#173f33" : "#63776a");
    rows.filter((d) => d.format === f).forEach((d, i) => {
      const y = y0 + 16 + i * 17;
      const color = gap ? blue : d[key] < 0 ? "#197453" : "#b35b2a";
      label(svg, l - 8, y + 4, d.phase, "end");
      svg.append("line").attr("x1", x(d[key + "_lo"])).attr("x2", x(d[key + "_hi"]))
        .attr("y1", y).attr("y2", y).attr("stroke", color).attr("stroke-width", 2);
      for (const v of [d[key + "_lo"], d[key + "_hi"]])
        svg.append("line").attr("x1", x(v)).attr("x2", x(v)).attr("y1", y - 4).attr("y2", y + 4).attr("stroke", color);
      const dot = svg.append("circle").attr("class", "phase-point").attr("cx", x(d[key])).attr("cy", y)
        .attr("r", 4.5).attr("fill", color).attr("tabindex", 0).attr("role", "img").attr("aria-label", describe(d));
      dot.on("pointermove", (e) => {tip(e, describe(d)); byId("phase-read").textContent = describe(d);})
        .on("pointerleave", untip).on("focus", () => {byId("phase-read").textContent = describe(d);});
      dot.append("title").text(describe(d));
      label(svg, w - 1, y + 4, gap ? d[key].toFixed(2) : signed(d[key], 4), "end").style("font-size", "11px");
    });
  });
  axis(svg, x, d3.axisBottom, 0, bottom, w < 430 ? 3 : 4, gap ? d3.format(".1f") : d3.format(".3f"));
  label(svg, (l + r) / 2, 168, gap ? "Mean absolute probability gap (pp)" : "M3 − M2 " + (mode === "loss" ? "log loss" : "Brier score"));
  const current = rows.filter((d) => d.format === game.format);
  const best = current.reduce((a, b) => (gap ? b[key] > a[key] : b[key] < a[key]) ? b : a);
  const worse = current.filter((d) => d[key + "_lo"] > 0);
  const prefix = game.format === "t20" ? "T20: " : "One-day: ";
  byId("phase-insight").textContent = gap
    ? prefix + "largest observed forecast gap in the " + best.phase.toLowerCase() + " (" + best[key].toFixed(2) + " pp)."
    : prefix + "largest observed gain: " + best.phase.toLowerCase() + ". " +
      (worse.length ? worse.map((d) => d.phase).join(" and ") + " favors M2 on this measure." : "Intervals are pointwise; compare each phase with zero.");
  byId("phase-read").textContent = "Opening states included; terminal states excluded. Later phases contain only chases still in progress.";
  const table = node("table"), head = node("thead"), hr = node("tr");
  ["Format / phase", "Matches", "States", "M2 loss", "M3 loss", "Δ loss [95% CI]", "Mean |ΔP|"].forEach((s) => hr.append(node("th", s)));
  head.append(hr); table.append(head);
  const body = node("tbody");
  for (const d of rows) {
    const tr = node("tr");
    [(d.format === "t20" ? "T20" : "One-day") + " / " + d.phase, number(d.matches), number(d.states),
      d.m2_log_loss.toFixed(4), d.m3_log_loss.toFixed(4), signed(d.delta_log_loss, 4) + " [" +
      signed(d.delta_log_loss_lo, 4) + ", " + signed(d.delta_log_loss_hi, 4) + "]", d.mean_abs_delta_pp.toFixed(2) + " pp"]
      .forEach((v) => tr.append(node("td", v)));
    body.append(tr);
  }
  table.append(body); byId("phase-table").replaceChildren(table);
}
