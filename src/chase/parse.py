import hashlib
from collections import Counter, defaultdict, deque
from pathlib import Path
from zipfile import ZipFile

import orjson
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from .settings import CUTOFF, FORMATS, ROOT, TRAIN_END, save_json, split

NOT_OUT = {"retired hurt", "retired not out"}
NON_BOWLER = NOT_OUT | {
    "run out",
    "retired out",
    "obstructing the field",
    "timed out",
    "handled the ball",
    "hit the ball twice",
}


def balls(innings):
    for over in innings.get("overs", []):
        for delivery in over["deliveries"]:
            yield over["over"], delivery


def is_legal(d):
    e = d.get("extras", {})
    return "wides" not in e and "noballs" not in e


def dismissals(d):
    return [w for w in d.get("wickets", []) if w["kind"] not in NOT_OUT]


def archive_catalog(archive, cutoff=CUTOFF):
    rows = []
    with ZipFile(archive) as z:
        for n in z.namelist():
            if not n.endswith(".json"):
                continue
            m = orjson.loads(z.read(n))
            i = m["info"]
            fmt = next(
                (k for k, f in FORMATS.items() if i["match_type"] in f.types), ""
            )
            reason = ""
            if i["gender"] != "male":
                reason = "outside_gender"
            elif max(i["dates"]) > cutoff:
                reason = "after_cutoff"
            elif i.get("balls_per_over", 6) != 6:
                reason = "non_six_ball_over"
            elif not fmt:
                reason = "outside_formats"
            rows.append(
                [
                    Path(n).stem,
                    n,
                    min(i["dates"]),
                    max(i["dates"]),
                    fmt,
                    i["match_type"],
                    i.get("overs", 0),
                    reason,
                    i["gender"],
                ]
            )
        license_text = z.read("LICENSE.txt")
    base = ROOT / "data/processed"
    base.mkdir(parents=True, exist_ok=True)
    (ROOT / "results").mkdir(parents=True, exist_ok=True)
    (ROOT / "data/CRICSHEET_LICENSE.txt").write_bytes(license_text)
    cols = ["id", "member", "date", "end", "fmt", "type", "overs", "reason", "gender"]
    catalog = pd.DataFrame(rows, columns=cols).sort_values(["date", "id"])
    catalog.to_csv(base / "catalog.csv", index=False)
    catalog[catalog.reason.ne("")].to_csv(
        ROOT / "results/archive_exclusions.csv", index=False
    )
    with open(archive, "rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    save_json(
        ROOT / "results/source.json",
        {
            "url": "https://cricsheet.org/downloads/all_json.zip",
            "sha256": digest,
            "bytes": Path(archive).stat().st_size,
            "cutoff": cutoff,
            "files": len(rows),
            "through_cutoff": int((catalog.end <= cutoff).sum()),
            "gender_counts": catalog.gender.value_counts().to_dict(),
            "date_range": [str(catalog.date.min()), str(catalog.date.max())],
            "global_exclusions": catalog[catalog.reason.ne("")]
            .reason.value_counts()
            .to_dict(),
        },
    )
    print("Catalog:", len(rows), "matches", flush=True)


def innings_total(inn):
    pen = inn.get("penalty_runs", {})
    return sum(d["runs"]["total"] for _, d in balls(inn)) + sum(pen.values())


def eligibility(m, fmt):
    i = m["info"]
    out = i["outcome"]
    innings = [n for n in m.get("innings", []) if not n.get("super_over")]
    if i.get("overs") != fmt.overs:
        return None, "scheduled_overs_mismatch"
    if len(innings) != 2:
        return None, "incomplete_regulation_innings"
    if len(innings) != len(m["innings"]) or "eliminator" in out or "bowl_out" in out:
        return None, "super_over_or_tiebreak"
    if "method" in out:
        return None, "adjusted_or_other_method"
    if "winner" not in out or not set(out.get("by", {})) & {"runs", "wickets"}:
        return None, "no_regulation_win"
    first, chase = innings
    if not chase.get("overs"):
        return None, "empty_chase"
    target = chase.get("target", {})
    if target.get("overs", fmt.overs) != fmt.overs:
        return None, "reduced_target_overs"
    expected = innings_total(first) + 1
    if target.get("runs") is not None and target.get("overs") is not None:
        if target["runs"] != expected:
            return None, "target_differs_from_first_plus_one"
        return (target["runs"], "recorded"), ""

    first_complete = (
        sum(is_legal(d) for _, d in balls(first)) == fmt.balls
        or sum(len(dismissals(d)) for _, d in balls(first)) == 10
    )
    if (
        first_complete
        and sum(is_legal(d) for _, d in balls(chase)) == fmt.balls
        and target.get("runs", expected) == expected
        and not i.get("missing")
    ):
        return (expected, "reconstructed"), ""
    return None, "missing_or_ambiguous_target"


def event_code(d):
    r = d["runs"]
    if dismissals(d):
        return 5
    if r["batter"] in (4, 6) and not r.get("non_boundary", False):
        return 3 if r["batter"] == 4 else 4
    if is_legal(d) and r["total"] == 0:
        return 1
    if r["batter"] == 0 and r["extras"]:
        return 6
    if r["batter"] in (1, 2, 3):
        return 2
    return 7


def player_totals(m):

    stats = defaultdict(lambda: [0] * 6)
    ids = m["info"].get("registry", {}).get("people", {})
    for inn in m.get("innings", []):
        if inn.get("super_over"):
            continue
        for _, d in balls(inn):
            e, r = d.get("extras", {}), d["runs"]
            a, b = ids.get(d["batter"]), ids.get(d["bowler"])
            if a:
                v = stats[a]
                v[0] += r["batter"]
                v[1] += int("wides" not in e)
            if b:
                v = stats[b]
                v[3] += r["batter"] + e.get("noballs", 0) + e.get("wides", 0)
                v[4] += is_legal(d)
                v[5] += sum(w["kind"] not in NON_BOWLER for w in d.get("wickets", []))
            for w in dismissals(d):
                who = ids.get(w["player_out"])
                if who:
                    stats[who][2] += 1
    return dict(stats)


def rates(vals):
    ar, ab, outs, br, bb, wk = vals
    return (
        ar / ab if ab else 1.0,
        ar / outs if outs else 25.0,
        br / bb if bb else 1.0,
        bb / wk if wk else 25.0,
    )


class History:
    def __init__(self):
        self.teams = defaultdict(lambda: 1500.0)
        self.player = defaultdict(lambda: [0] * 6)
        self.pool = [0] * 6
        self.pending = []
        self.frozen = None

    def advance(self, date):
        import heapq

        while self.pending and self.pending[0][0] < date:
            end, _, delta, p = heapq.heappop(self.pending)
            for team, change in delta.items():
                self.teams[team] += change
            for who, inc in p.items():
                a = self.player[who]
                for j, x in enumerate(inc):
                    a[j] += x
                    if end < TRAIN_END:
                        self.pool[j] += x
        if date >= TRAIN_END and self.frozen is None:
            self.frozen = rates(self.pool)

    def schedule(self, end, mid, m):
        import heapq

        info = m["info"]
        out = info["outcome"]
        delta = {}
        teams = info["teams"]
        if "winner" in out and len(teams) == 2 and out["winner"] in teams:
            a, b = teams
            expected = 1 / (1 + 10 ** ((self.teams[b] - self.teams[a]) / 400))
            change = 20 * (int(out["winner"] == a) - expected)
            delta = {a: change, b: -change}
        heapq.heappush(self.pending, (end, mid, delta, player_totals(m)))

    def profiles(self, ids):
        mu = self.frozen or rates(self.pool)
        result = {}
        for who in set(ids) | {""}:
            ar, ab, outs, br, bb, wk = self.player.get(who, [0] * 6)

            sr, avg = (
                (100 * mu[0], mu[1])
                if ab < 100
                else (
                    100 * (ar + 100 * mu[0]) / (ab + 100),
                    (ar + 5 * mu[1]) / (outs + 5),
                )
            )
            econ, bpw = (
                (6 * mu[2], mu[3])
                if bb < 100
                else (
                    6 * (br + 120 * mu[2]) / (bb + 120),
                    (bb + 120) / (wk + 120 / mu[3]),
                )
            )
            result[who] = (sr, avg, int(ab < 100), econ, bpw, int(bb < 100))
        return result


COLUMNS = """idx over delivery legal runs_needed balls_left wickets score phase terminal event bat_runs team_runs extras wicket_kind player_out striker partner bowler r1 b1 r2 b2 recent_runs recent_wickets sr_hi sr_lo avg_hi avg_lo set_balls limited_bat bowl_econ bowl_bpw limited_bowl""".split()


def states(m, fmt, target, hist):
    inn = [n for n in m["innings"] if not n.get("super_over")][1]
    ids = m["info"]["registry"]["people"]
    prof = hist.profiles(ids.values())
    sums = defaultdict(lambda: [0, 0])
    score = inn.get("penalty_runs", {}).get("pre", 0)
    if inn.get("penalty_runs", {}).get("post", 0):
        return None, "post_innings_penalty"
    legal = lost = 0
    recent = deque()
    rr = rw = 0
    rows = []

    def emit(
        idx, over, seq, ph, terminal, event, br, tr, extras, kind, departed, a, b, bow
    ):
        p, q, s = prof[a], prof[b], prof[bow]
        ar, ab = sums[a]
        nr, nb = sums[b]
        rows.append(
            (
                idx,
                over,
                seq,
                legal,
                target - score,
                fmt.balls - legal,
                10 - lost,
                score,
                ph,
                terminal,
                event,
                br,
                tr,
                extras,
                kind,
                departed,
                a,
                b,
                bow,
                ar,
                ab,
                nr,
                nb,
                rr,
                rw,
                max(p[0], q[0]),
                min(p[0], q[0]),
                max(p[1], q[1]),
                min(p[1], q[1]),
                ab + nb,
                p[2] + q[2],
                s[3],
                s[4],
                s[5],
            )
        )

    deliveries = list(balls(inn))
    if not deliveries:
        return None, "empty_chase"
    try:
        first = deliveries[0][1]
        opening = [ids[first[k]] for k in ("batter", "non_striker", "bowler")]
    except KeyError:
        return None, "unregistered_player"
    emit(0, 0, 0, 0, False, 0, 0, 0, "", "", "", *opening)
    seq = 0
    old = -1
    done = False
    for idx, (over, d) in enumerate(deliveries, 1):
        if done:
            return None, "deliveries_after_terminal"
        if over != old:
            old = over
            seq = 0
        seq += 1
        before = legal
        legal += is_legal(d)
        r = d["runs"]
        e = d.get("extras", {})
        ws = dismissals(d)
        score += r["total"]
        lost += len(ws)
        if legal > fmt.balls or lost > 10:
            return None, "inconsistent_ball_or_wicket_count"
        try:
            a, b, bow = (ids[d[k]] for k in ("batter", "non_striker", "bowler"))
        except KeyError:
            return None, "unregistered_player"
        sums[a][0] += r["batter"]
        sums[a][1] += int("wides" not in e)
        for w in d.get("wickets", []):
            if ids.get(w["player_out"]) == a:
                a = ""
            if ids.get(w["player_out"]) == b:
                b = ""

        if (not a or not b) and idx < len(deliveries):
            next_pair = deliveries[idx][1]
            try:
                a, b = ids[next_pair["batter"]], ids[next_pair["non_striker"]]
            except KeyError:
                return None, "unregistered_player"

        recent.append((before + 1, r["total"], len(ws)))
        rr += r["total"]
        rw += len(ws)
        while recent and recent[0][0] <= legal - fmt.window:
            _, x, y = recent.popleft()
            rr -= x
            rw -= y
        done = score >= target or lost == 10 or legal == fmt.balls
        kind = " + ".join(w["kind"] for w in d.get("wickets", []))
        emit(
            idx,
            over,
            seq,
            fmt.phase(before),
            done,
            event_code(d),
            r["batter"],
            r["total"],
            "+".join(sorted(e)),
            kind,
            " + ".join(w["player_out"] for w in d.get("wickets", [])),
            a,
            b,
            bow,
        )
    won = m["info"]["outcome"]["winner"] == inn["team"]
    if not done:
        return None, "no_verifiable_terminal"
    if (score >= target) != won:
        return None, "outcome_disagrees_with_state"
    margin = m["info"]["outcome"]["by"]
    if ("runs" in margin and target - 1 - score != margin["runs"]) or (
        "wickets" in margin and 10 - lost != margin["wickets"]
    ):
        return None, "margin_disagrees_with_state"
    return rows, ""


def build_format(archive, fmt):
    base = ROOT / "data/processed"
    cat = pd.read_csv(base / "catalog.csv", keep_default_na=False, dtype={"id": str})
    cat = cat[(cat.fmt == fmt.key) & (cat.reason == "")]
    hist = History()
    names = {}
    meta = []
    audit = []
    buf = []
    writer = None
    observations = 0

    def flush():
        nonlocal writer
        if not buf:
            return
        frame = pd.DataFrame.from_records(buf, columns=["id", *COLUMNS])
        for c in frame.select_dtypes("float"):
            frame[c] = frame[c].astype("float32")
        for c in frame.select_dtypes("int"):
            frame[c] = pd.to_numeric(frame[c], downcast="integer").astype("int32")
        tab = pa.Table.from_pandas(frame, preserve_index=False)
        if writer is None:
            writer = pq.ParquetWriter(
                base / (fmt.key + ".parquet"), tab.schema, compression="zstd"
            )
        writer.write_table(tab)
        buf.clear()

    audit_players = []
    last_year = None
    with ZipFile(archive) as z:
        for rec in cat.itertuples():
            m = orjson.loads(z.read(rec.member))
            i = m["info"]
            hist.advance(rec.date)
            if last_year and last_year != "2023" and rec.date[:4] == "2023":
                save_json(
                    ROOT / f"results/elo_end_2022_{fmt.key}.json",
                    sorted(hist.teams.items(), key=lambda x: -x[1]),
                )
            last_year = rec.date[:4]
            info, reason = eligibility(m, fmt)
            source = ""
            rows = None
            regs = [n for n in m.get("innings", []) if not n.get("super_over")]
            missing = int(
                len(regs) >= 2 and not (regs[1].get("target") or {}).get("runs")
            )
            if info:
                target, source = info
                rows, reason = states(m, fmt, target, hist)
            if rows:
                chasing = regs[1]["team"]
                defending = regs[0]["team"]
                people = i["registry"]["people"]
                names.update({v: k for k, v in people.items()})
                intl = i.get("team_type") == "international"
                meta.append(
                    dict(
                        id=rec.id,
                        date=rec.date,
                        season=str(i.get("season", "")),
                        fmt=fmt.key,
                        type=rec.type,
                        team_type=i.get("team_type", ""),
                        status=(
                            "Official" if rec.type in ("T20", "ODI") else "Non-official"
                        )
                        if intl
                        else "Domestic",
                        chase=chasing,
                        defend=defending,
                        venue=i.get("venue", ""),
                        competition=i.get("event", {}).get("name", ""),
                        target=target,
                        won=int(i["outcome"]["winner"] == chasing),
                        elo=hist.teams[chasing] - hist.teams[defending],
                        split=split(rec.date),
                        target_source=source,
                    )
                )
                buf.extend((rec.id, *r) for r in rows)
                observations += len(rows)
                if len(buf) >= 28000:
                    flush()
                for who in ("V Kohli", "JC Buttler", "RG Sharma"):
                    if who in people and (
                        not audit_players or audit_players[-1][0] != rec.date[:7]
                    ):
                        pid = people[who]
                        audit_players.append(
                            [
                                rec.date[:7],
                                rec.date,
                                rec.id,
                                who,
                                pid,
                                hist.player.get(pid, [0] * 6)[1],
                            ]
                        )
                        break
            audit.append(
                [rec.id, rec.date, rec.type, reason or "kept", source, missing]
            )

            if i["overs"] == fmt.overs:
                hist.schedule(rec.end, rec.id, m)
    flush()
    if writer:
        writer.close()
    if not meta:
        raise ValueError("No eligible " + fmt.key + " chases")
    save_json(base / f"meta_{fmt.key}.json", meta)
    save_json(base / f"names_{fmt.key}.json", names)
    pd.DataFrame(
        audit,
        columns=["id", "date", "type", "decision", "target_source", "target_missing"],
    ).to_csv(ROOT / f"results/audit_{fmt.key}.csv", index=False)
    pd.DataFrame(
        audit_players,
        columns=["month", "date", "match", "player", "id", "prior_balls_faced"],
    ).to_csv(ROOT / f"results/history_check_{fmt.key}.csv", index=False)
    save_json(
        ROOT / f"results/cohort_{fmt.key}.json",
        {
            "kept": len(meta),
            "rows": observations,
            "won": sum(m["won"] for m in meta),
            "splits": dict(Counter(m["split"] for m in meta)),
            "decisions": dict(Counter(x[3] for x in audit)),
            "missing_targets": sum(x[-1] for x in audit),
            "reconstructed": sum(
                x[4] == "reconstructed" and x[3] == "kept" for x in audit
            ),
        },
    )
    print(fmt.key, len(meta), "clean chases,", observations, "states", flush=True)
