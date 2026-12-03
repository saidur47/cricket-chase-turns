"use strict";
const cache = new Map();
const gameParams = new URLSearchParams(location.search);
const Nballs = () => (game.format === "t20" ? 120 : 300);
function fetchJSON(path) {
  if (!cache.has(path))
    cache.set(
      path,
      fetch("data/" + path)
        .then((r) => {
          if (!r.ok)
            throw Error("Could not load " + path + " (" + r.status + ").");
          return r.json();
        })
        .catch((e) => {
          cache.delete(path);
          throw e;
        }),
    );
  return cache.get(path);
}
function unpack(str, wide = false) {
  const v = Uint8Array.from(atob(str), (c) => c.charCodeAt(0));
  if (!wide) return v;
  return Uint16Array.from(
    { length: v.length / 2 },
    (_, i) => v[2 * i] + v[2 * i + 1] * 256,
  );
}
function decode(raw, m) {
  const fields = {};
  for (const k of [
    "p",
    "p2",
    "p3",
    "score",
    "wickets",
    "legal",
    "event",
    "a",
    "b",
    "bow",
    "r1",
    "b1",
    "r2",
    "b2",
    "bat",
  ]) {
    fields[k] = unpack(raw[k], ["p", "p2", "p3"].includes(k) || raw.wide.includes(k));
  }
  const f = fields,
    rows = [],
    overs = new Map(raw.overs),
    letters = raw.players;
  let score = 0,
    legal = 0,
    ov = 0,
    inOver = 0;
  for (let i = 0; i < f.p.length; i++) {
    if (overs.has(i)) {
      ov = overs.get(i);
      inOver = 0;
    }
    const num = inOver + 1;
    legal += f.legal[i];
    inOver += f.legal[i];
    score += f.score[i];
    const [kind, extras, departed] = raw.detail[i] || ["", "", ""];
    const name = eventNames[f.event[i]];
    const p = f.p[i] / 1000;
    const d = {
      i,
      legal,
      score,
      ov,
      need: Math.max(0, m.target - score),
      wk: f.wickets[i],
      p,
      p2: f.p2[i] / 1000,
      p3: f.p3[i] / 1000,
      dp: i ? Math.round((p - rows[i - 1].p) * 1000) / 10 : 0,
      event: f.event[i],
      label: name,
      ball: i
        ? ov +
          "." +
          num +
          (f.legal[i] ? "" : extras.includes("wides") ? " wd" : " nb")
        : "Before ball 1",
      a: letters[f.a[i]],
      b: letters[f.b[i]],
      bow: letters[f.bow[i]],
      r1: f.r1[i],
      b1: f.b1[i],
      r2: f.r2[i],
      b2: f.b2[i],
      kind,
      extras,
      departed,
      br: f.bat[i],
      isLegal: !!f.legal[i],
      sx: legal,
    };
    rows.push(d);
  }
  for (let i = 1; i < rows.length; ) {
    if (rows[i].isLegal) {
      i++;
      continue;
    }
    let end = i;
    while (end < rows.length && !rows[end].isLegal) end++;
    for (let j = i; j < end; j++)
      rows[j].sx = rows[i - 1].legal + (j - i + 1) / (end - i + 1);
    i = end;
  }
  const filters = {
    Wickets: new Set(),
    Boundaries: new Set(),
    "Swing >10 pp": new Set(),
    "Dot-ball runs (3+)": new Set(),
  };
  let dots = [];
  function flushDots() {
    if (dots.length >= 3)
      for (const j of dots) filters["Dot-ball runs (3+)"].add(j);
    dots = [];
  }
  for (const d of rows.slice(1)) {
    if (d.event === 5) filters.Wickets.add(d.i);
    if (d.event === 3 || d.event === 4) filters.Boundaries.add(d.i);
    if (Math.abs(d.dp) > 10) filters["Swing >10 pp"].add(d.i);
    if (d.event === 1) dots.push(d.i);
    else flushDots();
  }
  flushDots();
  const ranked = rows
    .slice(1)
    .sort((a, b) => Math.abs(b.dp) - Math.abs(a.dp) || a.i - b.i)
    .slice(0, 3);
  return { rows, meta: m, ranked, filters };
}
function batterText(u) {
  const batters = [[u.a, u.r1, u.b1], [u.b, u.r2, u.b2]]
    .filter(([name]) => name)
    .map(([name, runs, balls]) => name + " " + runs + " (" + balls + ")");
  return batters.join(" · ") || "Innings complete";
}
function setStatus(t) {
  byId("status").textContent = t;
}
function errorMessage(e) {
  setStatus("");
  const box = byId("error");
  box.hidden = false;
  box.textContent =
    e.message +
    " Start the app using the local server command in README.md, then reload.";
}
function selectDelivery(i, link) {
  if (!game.match) return;
  game.selected = Math.max(0, Math.min(i, game.match.rows.length - 1));
  const u = game.match.rows[game.selected];
  byId("ballslider").value = u.i;
  byId("previous").disabled = u.i === 0;
  byId("next").disabled = u.i === game.match.rows.length - 1;
  byId("read-over").textContent = u.i ? "Over " + u.ball : "Before ball 1";
  byId("read-state").textContent =
    u.score +
    "/" +
    (10 - u.wk) +
    " · " +
    u.need +
    " needed off " +
    (Nballs() - u.legal) +
    ".";
  byId("read-batters").textContent =
    batterText(u) + (u.bow ? " · Bowler: " + u.bow : "");
  byId("read-event").textContent = u.i
    ? u.label +
      (u.kind ? " · " + (u.departed || "") + " (" + u.kind + ")" : "") +
      (u.extras ? " · " + u.extras : "") +
      " · " +
      signed(u.dp) +
      " pp (M3 swing)"
    : "Opening state, before any delivery.";
  byId("read-m2").textContent = pct(u.p2);
  byId("read-m3").textContent = pct(u.p3);
  byId("read-gap").textContent = signed(100 * (u.p3 - u.p2)) + " pp";
  if (game.chartSelect) game.chartSelect(u.i);
  if (link && Number(byId("wickets").value) !== u.wk) {
    byId("wickets").value = u.wk;
    byId("wlabel").textContent = u.wk;
    drawHeat();
  }
  if (game.heatMarker) game.heatMarker();
  heatStateText();
}
function heatStateText() {
  if (!game.match || !game.data) return;
  const u = game.match.rows[game.selected],
    h = game.data.heat;
  const wickets = Number(byId("wickets").value);
  if (wickets !== u.wk) {
    byId("heatread").textContent =
      "Exploring " +
      wickets +
      " wickets in hand. The selected delivery had " +
      u.wk +
      ".";
    return;
  }
  if (u.need > h.max_runs) {
    byId("heatread").textContent =
      "The selected state needs " + u.need + " runs, beyond this grid.";
    return;
  }
  const j = u.need ? Math.max(1, Math.round(u.need / h.runs_step)) : 0,
    k =
      u.legal === Nballs()
        ? 0
        : Math.max(1, Math.round((Nballs() - u.legal) / h.balls_step));
  byId("heatread").textContent =
    "Selected state: " +
    u.need +
    " off " +
    (Nballs() - u.legal) +
    ", " +
    u.wk +
    " wickets. " +
    (game.format === "oneday"
      ? "Nearest grid estimate: "
      : "Baseline estimate: ") +
    pct(h.decoded[wickets][j * h.nb + k] / 1000) +
    ".";
}
function updateQuick() {
  const host = byId("quickfilters");
  host.replaceChildren();
  for (const [text, ids] of Object.entries(game.match.filters)) {
    const b = node("button", text);
    b.append(node("b", String(ids.size)));
    b.title = ids.size + " matching deliveries in this chase";
    b.setAttribute("aria-pressed", String(game.highlight === text));
    b.onclick = () => {
      game.highlight = game.highlight === text ? "" : text;
      updateQuick();
      if (game.highlightStrip) game.highlightStrip();
    };
    host.append(b);
  }
}
function selectedMatchText(m) {
  return m.chase + " chasing " + m.defend;
}
function matchesFilter(m) {
  if (!game.filter) return true;
  const k = game.data.turn.events.indexOf(game.filter.event),
    h = phaseNames.indexOf(game.filter.phase);
  if (m.split !== "test") return false;
  const band = ["low", "close", "high"].indexOf(game.filter.band);
  const masks = band < 0 ? m.mask : m.pressure_masks[band];
  return Boolean(masks[h] & (1 << k));
}
function showResults() {
  if (!game.data) return;
  const input = byId("search"),
    host = byId("results"),
    matches = game.searchEngine.search(input.value, matchesFilter);
  host.replaceChildren();
  host.append(node("p", number(matches.length) + " matching chases" +
    (matches.length > game.searchShown ? " · showing " + number(game.searchShown) : "")));
  if (!matches.length) {
    host.append(node("p", /\btests?\b/i.test(input.value)
      ? "Test cricket is outside this collection. Search for held-out to see 2023–26 chases."
      : game.filter
      ? "No matches with the active turning-point filter. Use Clear event filter to search all matches."
      : "No matching chases in this format. Try another team, year, or batting role."));
  }
  for (const m of matches.slice(0, game.searchShown)) {
    const b = node("button", selectedMatchText(m));
    b.setAttribute("data-match", m.id);
    b.append(node("span", m.date + " · " + (m.competition || m.status)));
    b.onclick = () => {
      input.value = "";
      closeResults();
      loadMatch(m.id);
    };
    host.append(b);
  }
  if (matches.length > game.searchShown) {
    const more = node("button", "Show more matches (" +
      number(matches.length - game.searchShown) + " remaining)");
    more.className = "load-more";
    more.onclick = () => {
      const prior = game.searchShown;
      game.searchShown += 20;
      showResults();
      host.querySelectorAll("button[data-match]")[prior]?.focus();
    };
    host.append(more);
  }
  host.hidden = false;
  input.setAttribute("aria-expanded", "true");
}
function closeResults() {
  byId("results").hidden = true;
  byId("search").setAttribute("aria-expanded", "false");
}
function applyEvent(u) {
  game.filter = { event: u.event, phase: u.phase, band: u.band };
  game.searchShown = 20;
  byId("search").value = "";
  const count = game.records.filter(matchesFilter).length;
  byId("filterstatus").hidden = false;
  byId("filterstatus").querySelector("span").textContent =
    u.event + " · " + u.phase + " · " + byId("pressure").selectedOptions[0].text + " · " + number(count) + " held-out matches.";
  untip();
  byId("search").focus({ preventScroll: true });
  byId("main").scrollIntoView({ behavior: "smooth", block: "start" });
  showResults();
}
function summaryTable() {
  const stats = game.global.formats[game.format];
  const cohort = stats.cohort;
  const rows = stats.rows.filter((r) => r.phase === "All" && r.model !== "constant");
  const t = node("table"),
    head = node("thead"),
    hr = node("tr");
  ["Model", "Log loss", "Brier"].forEach((txt) =>
    hr.append(node("th", txt)),
  );
  head.append(hr);
  t.append(head);
  const body = node("tbody");
  rows.forEach((r) => {
    const tr = node("tr");
    if (r.model === stats.chosen) tr.className = "selectedrow";
    [
      {constant: "Constant", m1: "M1 · State", m2: "M2 · Context", m3: "M3 · Players"}[r.model],
      r.log_loss.toFixed(4),
      r.brier.toFixed(4),
    ].forEach((v) => tr.append(node("td", v)));
    body.append(tr);
  });
  t.append(body);
  byId("metricstable").replaceChildren(t);
  const dates = byId("testdates");
  dates.textContent =
    number(cohort.splits.test) +
    " held-out chases (2023–26), through " +
    game.global.cutoff +
    ". Highlighted model drives the explorer.";
  const b = stats.bootstrap;
  byId("bootstrap").textContent =
    "Player model minus team model: " +
    signed(b.difference, 4) +
    " log loss (95% match-bootstrap interval " +
    signed(b.lo, 4) +
    " to " +
    signed(b.hi, 4) +
    "). Lower log loss is better.";
  const pat = node("table", undefined, "pattern-table"),
    top = node("tr");
  ["Pattern", "Phase", "Count", "Median pp"].forEach((x) =>
    top.append(node("th", x)),
  );
  pat.append(top);
  for (const row of game.data.turn.patterns.slice(0, 8)) {
    const tr = node("tr");
    [row.pattern, row.phase, number(row.count), signed(row.median)].forEach(
      (x) => tr.append(node("td", x)),
    );
    pat.append(tr);
  }
  byId("patternrows").replaceChildren(pat);
}
async function loadMatch(id) {
  const serial = ++game.matchToken,
    version = game.token,
    m = game.records.find((d) => d.id === id);
  if (!m) return;
  setStatus("Loading match…");
  try {
    const raw = await fetchJSON("matches/" + id.slice(-2) + "/" + id + ".json");
    if (serial !== game.matchToken || version !== game.token) return;
    game.match = decode(raw, m);
    game.selected = 0;
    game.highlight = "";
    byId("matchtitle").textContent = selectedMatchText(m);
    const result = m.won ? "Chase won" : "Chase lost";
    byId("matchmeta").textContent = [m.date, m.competition || m.status, m.venue]
      .filter(Boolean)
      .join(" · ");
    byId("matchkicker").textContent =
      "Match explorer · " +
      {
        train: "training set",
        validation: "validation set",
        test: "held-out (2023–26)",
      }[m.split];
    const last = game.match.rows.at(-1);
    byId("target").textContent = m.target;
    byId("finalscore").textContent = last.score + "/" + (10 - last.wk);
    byId("modelnote").textContent =
      result +
      " · " +
      modelNames[game.global.formats[game.format].chosen] +
      " drives event swings. Both curves show the same chase.";
    byId("ballslider").max = game.match.rows.length - 1;
    byId("featured").value =
      Object.entries(game.data.index.presets).find(([, v]) => v === id)?.[0] ||
      "";
    updateQuick();
    drawTrajectory();
    const top = byId("topturns");
    top.replaceChildren();
    game.match.ranked.forEach((u, i) => {
      const b = node(
        "button",
        i + 1 + ". " + u.label + " · " + u.ball + " · " + signed(u.dp) + " pp",
      );
      b.onclick = () => selectDelivery(u.i, true);
      top.append(b);
    });
    selectDelivery(0, true);
    const url = new URL(location.href);
    url.searchParams.set("format", game.format);
    url.searchParams.set("match", id);
    history.replaceState(null, "", url);
    setStatus("");
  } catch (e) {
    if (serial === game.matchToken && version === game.token) errorMessage(e);
  }
}
async function setFormat(f, initialId) {
  const version = ++game.token;
  game.matchToken++;
  game.format = f;
  game.match = null;
  game.data = null;
  game.filter = null;
  game.chartSelect = null;
  game.heatMarker = null;
  game.highlightStrip = null;
  byId("filterstatus").hidden = true;
  byId("search").value = "";
  byId("matchtitle").textContent = "Loading match…";
  byId("error").hidden = true;
  closeResults();
  setStatus("Loading " + (f === "t20" ? "T20" : "one-day") + " matches…");
  document.querySelector('input[name="format"][value="' + f + '"]').checked =
    true;
  try {
    const [index, heat, turn, cal, all, c1, c2, phaseT20, phaseOneDay] = await Promise.all([
      fetchJSON("index_" + f + ".json"),
      fetchJSON("heatmap_" + f + ".json"),
      fetchJSON("turning_points_" + f + ".json"),
      fetchJSON("calibration_" + f + ".json"),
      fetchJSON("metrics.json"),
      fetchJSON("compare_t20.json"),
      fetchJSON("compare_oneday.json"),
      fetchJSON("phase_comparison_t20.json"),
      fetchJSON("phase_comparison_oneday.json"),
    ]);
    if (version !== game.token) return;
    if (!heat.decoded) heat.decoded = heat.grids.map((s) => unpack(s, true));
    game.data = { index, heat, turn, cal };
    game.global = all;
    game.comp = { t20: c1, oneday: c2 };
    game.phases = { t20: phaseT20, oneday: phaseOneDay };
    game.searchEngine = ChaseSearch.create(index.matches.map((row) =>
      Object.fromEntries(index.columns.map((k, i) => [k, row[i]]))));
    game.records = game.searchEngine.records;
    game.searchShown = 20;
    byId("indexcount").textContent = number(game.records.length) + " chases";
    const featured = byId("featured");
    featured.replaceChildren();
    featured.add(new Option("Choose a match…", ""));
    for (const [k] of Object.entries(index.presets))
      featured.add(new Option(k, k));
    byId("turnmodel").textContent = modelNames[all.formats[f].chosen] + " model · held-out (2023–26)";
    summaryTable();
    drawHeat();
    drawScatter();
    drawCal();
    drawCompare();
    drawPhaseComparison();
    await loadMatch(
      game.records.some((m) => m.id === initialId)
        ? initialId
        : index.presets["World Cup final"] || game.records[0].id,
    );
  } catch (e) {
    if (version === game.token) errorMessage(e);
  }
}
document
  .querySelectorAll('input[name="format"]')
  .forEach((el) => (el.onchange = () => setFormat(el.value)));
byId("featured").onchange = (e) => {
  if (e.target.value) {
    game.filter = null;
    byId("filterstatus").hidden = true;
    closeResults();
    loadMatch(game.data.index.presets[e.target.value]);
  }
};
byId("search").addEventListener("input", () => {
  game.searchShown = 20;
  showResults();
});
byId("search").addEventListener("focus", showResults);
byId("search").onkeydown = (e) => {
  if (e.key === "ArrowDown") {
    e.preventDefault();
    byId("results").querySelector("button[data-match]")?.focus();
  }
  if (e.key === "Escape") closeResults();
  if (e.key === "Enter") {
    byId("results").querySelector("button[data-match]")?.click();
  }
};
byId("results").onkeydown = (e) => {
  const b = e.target;
  if (e.key === "ArrowDown" || e.key === "ArrowUp") {
    e.preventDefault();
    (e.key === "ArrowDown"
      ? b.nextElementSibling
      : b.previousElementSibling
    )?.focus();
  }
  if (e.key === "Escape") {
    byId("search").focus();
    closeResults();
  }
};
document.addEventListener("click", (e) => {
  if (!e.target.closest(".searchbox") && !e.target.closest(".glyph"))
    closeResults();
});
document.addEventListener("focusin", (e) => {
  if (!e.target.closest(".searchbox")) closeResults();
});
byId("clearfilter").onclick = () => {
  game.filter = null;
  game.searchShown = 20;
  byId("filterstatus").hidden = true;
  byId("search").focus();
  showResults();
};
byId("wickets").oninput = (e) => {
  byId("wlabel").textContent = e.target.value;
  drawHeat();
  heatStateText();
};
function resetScatterFilter() {
  game.filter = null;
  game.searchShown = 20;
  byId("filterstatus").hidden = true;
  closeResults();
  drawScatter();
}
byId("eventgroup").onchange = resetScatterFilter;
byId("pressure").onchange = resetScatterFilter;
byId("ballslider").oninput = (e) =>
  selectDelivery(Number(e.target.value), true);
byId("previous").onclick = () => selectDelivery(game.selected - 1, true);
byId("next").onclick = () => selectDelivery(game.selected + 1, true);
let resizeTimer;
window.addEventListener("resize", () => {
  clearTimeout(resizeTimer);
  resizeTimer = setTimeout(() => {
    if (!game.data) return;
    drawTrajectory();
    drawHeat();
    drawScatter();
    drawCal();
    drawCompare();
    drawPhaseComparison();
    if (game.match) selectDelivery(game.selected, false);
  }, 110);
});
if (location.hostname.endsWith(".github.io")) {
  const repo = location.pathname.split("/").filter(Boolean)[0];
  if (repo) {
    byId("repo").href =
      "https://github.com/" + location.hostname.split(".")[0] + "/" + repo;
    byId("repo").hidden = false;
  }
}

function openMethods() {
  byId("methods").showModal();
}
for (const id of ["open-method", "open-phase", "open-sources"]) byId(id).onclick = openMethods;
byId("close-method").onclick = () => byId("methods").close();
byId("methods").addEventListener("click", (e) => {
  if (e.target === byId("methods")) {
    const r = e.target.getBoundingClientRect();
    if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) e.target.close();
  }
});
byId("phase-metric").onchange = drawPhaseComparison;

legend(
  "striplegend",
  eventNames.slice(1).map((e) => [e, eventColors[e]]),
);
setFormat(
  gameParams.get("format") === "oneday" ? "oneday" : "t20",
  gameParams.get("match"),
);
