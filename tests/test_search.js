"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const ChaseSearch = require("../docs/search.js");

for (const [format, chasingCount, defendingCount] of [
  ["t20", 107, 145],
  ["oneday", 247, 198],
]) {
  const file = path.join(__dirname, "../docs/data/index_" + format + ".json");
  const data = JSON.parse(fs.readFileSync(file, "utf8"));
  const raw = data.matches.map((row) => Object.fromEntries(
    data.columns.map((column, i) => [column, row[i]]),
  ));
  const engine = ChaseSearch.create(raw);
  assert.equal(engine.search("test").length, 0);
  assert.equal(engine.search("Test matches").length, 0);
  assert.deepEqual(engine.search("held-out").map((m) => m.id), raw.filter((m) => m.split === "test").map((m) => m.id));
  assert.deepEqual(engine.search("held-out (2023–26)").map((m) => m.id), engine.search("held-out").map((m) => m.id));
  assert.ok(engine.search("held-out India chasing").every((m) => m.split === "test" && m.chase === "India"));
  const indiaChasing = engine.search("India chasing");
  const indiaDefending = engine.search("India defending");
  assert.equal(indiaChasing.length, chasingCount);
  assert.equal(indiaDefending.length, defendingCount);
  assert.ok(indiaChasing.every((m) => m.chase === "India"));
  assert.ok(indiaDefending.every((m) => m.defend === "India"));
  assert.deepEqual(engine.search("INDIA, CHASING!").map((m) => m.id),
    indiaChasing.map((m) => m.id));
  assert.deepEqual(engine.search("chasing India").map((m) => m.id),
    indiaChasing.map((m) => m.id));
  assert.deepEqual(engine.search("India batting second").map((m) => m.id),
    indiaChasing.map((m) => m.id));
  assert.deepEqual(engine.search("India bowling first").map((m) => m.id),
    indiaChasing.map((m) => m.id));
  assert.deepEqual(engine.search("India batting first").map((m) => m.id),
    indiaDefending.map((m) => m.id));
  assert.ok(engine.search("India vs Pakistan").every((m) =>
    [m.chase, m.defend].includes("India") &&
    [m.chase, m.defend].includes("Pakistan")));
  assert.ok(engine.search("India chasing Pakistan").length > 0);
  assert.ok(engine.search("India chasing Pakistan").every((m) =>
    m.chase === "India" && m.defend === "Pakistan"));
  assert.ok(engine.search("Pakistan chasing India").every((m) =>
    m.chase === "Pakistan" && m.defend === "India"));
  assert.ok(engine.search("India vs Pakistan chasing").every((m) =>
    m.chase === "Pakistan" && m.defend === "India"));
  assert.ok(engine.search("India chasing 2024").every((m) =>
    m.chase === "India" && m.date.includes("2024")));
  assert.ok(engine.search("India chasing non-official").every((m) =>
    m.chase === "India" && ChaseSearch.normalize(m.status) === "non official"));
  assert.ok(engine.search("official India chasing").every((m) =>
    m.chase === "India" && m.status === "Official"));
  assert.ok(engine.search("India chasing domestic").every((m) =>
    m.chase === "India" && m.status === "Domestic"));
  assert.equal(engine.search(raw[0].id)[0].id, raw[0].id);
  assert.ok(engine.search(raw[0].date).length >= 1);
  assert.ok(engine.search(raw[0].date).every((m) => m.date === raw[0].date));
  assert.deepEqual(engine.search("India chasing", (m) => m.split === "test")
    .map((m) => m.id), indiaChasing.filter((m) => m.split === "test")
    .map((m) => m.id));
  const state = engine.parse("Show me India chasing against Pakistan in 2024");
  assert.ok(state.mentions.some((entry) => entry.name === "india"));
  assert.ok(state.mentions.some((entry) => entry.name === "pakistan"));
  assert.ok(state.years.includes("2024"));
  console.log(format + ": " + indiaChasing.length + " India chasing, " +
    indiaDefending.length + " India defending; all search tests passed");
}
