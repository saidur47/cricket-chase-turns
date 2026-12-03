"use strict";

const ChaseSearch = (() => {
  const ignore = new Set([
    "a", "all", "and", "any", "are", "at", "between", "by", "find", "for", "from",
    "game", "games", "in", "innings", "is", "match", "matches", "me", "of", "on",
    "played", "please", "show", "team", "teams", "the", "that", "was", "were",
    "when", "where", "which", "who", "with", "against", "versus", "vs", "v",
  ]);

  function normalize(value) {
    return String(value ?? "")
      .normalize("NFKD")
      .replace(/[\u0300-\u036f]/g, "")
      .toLowerCase()
      .replace(/['’]/g, "")
      .replace(/[^a-z0-9]+/g, " ")
      .trim()
      .replace(/\s+/g, " ");
  }

  function prepare(match) {
    const data = { ...match };
    data._chase = normalize(data.chase);
    data._defend = normalize(data.defend);
    data._status = normalize(data.status);
    data._search = normalize([
      data.id, data.date, data.chase, data.defend, data.competition,
      data.venue, data.status, { train: "training", validation: "validation", test: "held out heldout" }[data.split], data.season,
    ].join(" "));
    return data;
  }

  function roleAt(words, index) {
    const word = words[index];
    if (["chasing", "chase", "chases", "chased", "chaser"].includes(word))
      return { role: "chase", length: 1 };
    if (["defending", "defend", "defends", "defended", "defender"].includes(word))
      return { role: "defend", length: 1 };
    if (["batting", "batted", "bat", "bats"].includes(word)) {
      if (["second", "2nd"].includes(words[index + 1]))
        return { role: "chase", length: 2 };
      if (["first", "1st"].includes(words[index + 1]))
        return { role: "defend", length: 2 };
    }
    if (["bowling", "bowled", "bowl"].includes(word)) {
      if (["first", "1st"].includes(words[index + 1]))
        return { role: "chase", length: 2 };
      if (["second", "2nd"].includes(words[index + 1]))
        return { role: "defend", length: 2 };
    }
    if (["setting", "set", "sets"].includes(word) && words[index + 1] === "target")
      return { role: "defend", length: 2 };
    return null;
  }

  function create(rawRecords) {
    const records = rawRecords.map(prepare);
    const names = new Map();
    for (const record of records) {
      for (const value of [record.chase, record.defend]) {
        const normalized = normalize(value);
        if (!names.has(normalized)) names.set(normalized, normalized.split(" "));
      }
    }
    const teamsByStart = new Map();
    for (const [name, parts] of names) {
      if (!teamsByStart.has(parts[0])) teamsByStart.set(parts[0], []);
      teamsByStart.get(parts[0]).push({ name, parts });
    }
    for (const options of teamsByStart.values())
      options.sort((a, b) => b.parts.length - a.parts.length || b.name.length - a.name.length);

    function parse(query) {
      const dates = [];
      let split = "";
      const withoutSplit = String(query ?? "").replace(/\bheld[\s-]?out\b(?:\s*\(2023\s*[-–—]\s*(?:20)?26\))?/gi, () => {
        split = "test";
        return " ";
      });
      const withoutDates = withoutSplit.replace(
        /\b((?:18|19|20)\d{2})[-/.](\d{1,2})[-/.](\d{1,2})\b/g,
        (_, year, month, day) => {
          dates.push(year + "-" + month.padStart(2, "0") + "-" + day.padStart(2, "0"));
          return " ";
        },
      );
      const words = normalize(withoutDates).split(" ").filter(Boolean);
      const taken = new Set();
      const mentions = [];
      for (let i = 0; i < words.length;) {
        const match = (teamsByStart.get(words[i]) || []).find((candidate) =>
          candidate.parts.every((word, j) => words[i + j] === word),
        );
        if (match) {
          mentions.push({ name: match.name, start: i, end: i + match.parts.length - 1 });
          for (let j = i; j < i + match.parts.length; j++) taken.add(j);
          i += match.parts.length;
        } else {
          i++;
        }
      }
      const roles = [];
      for (let i = 0; i < words.length; i++) {
        if (taken.has(i)) continue;
        const role = roleAt(words, i);
        if (!role) continue;
        roles.push({ ...role, position: i });
        for (let j = i; j < i + role.length; j++) taken.add(j);
        i += role.length - 1;
      }
      let status = "";
      for (let i = 0; i < words.length; i++) {
        if (taken.has(i)) continue;
        if (words[i] === "non" && words[i + 1] === "official" && !taken.has(i + 1)) {
          status = "non official";
          taken.add(i);
          taken.add(i + 1);
          i++;
        } else if (["official", "domestic"].includes(words[i])) {
          status = words[i];
          taken.add(i);
        }
      }
      const assigned = [];
      for (const role of roles) {
        if (!mentions.length) continue;
        const closest = mentions.reduce((best, entry) => {
          const distance = role.position < entry.start
            ? entry.start - role.position
            : role.position > entry.end
              ? role.position - entry.end
              : 0;
          const left = entry.end < role.position ? 0 : 1;
          if (!best || distance < best.distance ||
              (distance === best.distance && left < best.left))
            return { name: entry.name, distance, left };
          return best;
        }, null);
        assigned.push({ role: role.role, name: closest.name });
      }
      const years = [];
      for (let i = 0; i < words.length; i++) {
        if (!taken.has(i) && /^(?:18|19|20)\d{2}$/.test(words[i])) {
          years.push(words[i]);
          taken.add(i);
        }
      }
      const other = words.filter((word, i) => !taken.has(i) && !ignore.has(word));
      return { mentions, assigned, other, status, years, dates, split };
    }

    function matches(record, parsed) {
      if (parsed.split && record.split !== parsed.split) return false;
      if (parsed.other.includes("test") || parsed.other.includes("tests")) return false;
      if (parsed.status && record._status !== parsed.status) return false;
      if (parsed.dates.length && !parsed.dates.every((date) => String(record.date) === date)) return false;
      if (parsed.years.length && !parsed.years.every((year) => String(record.date).startsWith(year))) return false;
      if (parsed.mentions.length && !parsed.mentions.every((team) =>
        record._chase === team.name || record._defend === team.name))
        return false;
      if (parsed.assigned.some((value) =>
        record[value.role === "chase" ? "_chase" : "_defend"] !== value.name))
        return false;
      return parsed.other.every((word) => record._search.includes(word));
    }

    function search(query, predicate = () => true) {
      const parsed = parse(query);
      return records.filter((record) => predicate(record) && matches(record, parsed));
    }

    return { records, search, parse };
  }

  return { normalize, create };
})();

if (typeof module !== "undefined" && module.exports) module.exports = ChaseSearch;
