"""Backtest of the -4 hit threshold on the vaastav history (same cache and model rows as calibrate_decisions.py).

Run: python calibrate_hits.py      (needs /tmp/claude-0/calib/<season>.csv; calibrate.load_season downloads them)

Setup: for every gameweek t, 60 ownership-style squads (2/5/5/3 drawn from the better half of each position by blended value).
Each squad makes its best free swap first; the HIT CANDIDATE is the best remaining swap (different out and in player, in-price <= out-price + 1.0).
For that candidate we know what the model said over t..t+2 (sum of model xp, in minus out) and what really happened (sum of points).
Realised net = realised 3-gameweek gain - 4.  Rules compared:
  current  value gain (xp_t + 0.35 xp_t+1, the metric plan_transfers uses) >= HIT_COST + 1.5 = 5.5
  owner    predicted 3-gameweek gain - 4 >= 4.0 (HIT_NET_MIN)
  flagged  out player blanks in t (no fixture): predicted 3-gameweek gain - 4 >= 2.5 (HIT_NET_MIN_FLAGGED).  The history has no injury flags, so a blank
           gameweek is the only flagged case that can be reconstructed.
"""
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ai_team
import calibrate_decisions as CD

SEASONS = ("2023-24", "2024-25", "2025-26")
NEXT_W = ai_team.NEXT_WEIGHT
HIT = ai_team.HIT_COST


def candidates(data, seed=11, draws=60):
    rnd = random.Random(seed)
    gws = sorted({g for (_, g) in data})
    out = []
    for t in gws:
        if not all(any(gg == t + k for (_, gg) in data) for k in (1, 2)):
            continue
        cur = {e: r for (e, gg), r in data.items() if gg == t}
        later = [{e: r for (e, gg), r in data.items() if gg == t + k} for k in (1, 2)]
        prev = {e for (e, gg) in data if gg == t - 1}

        def seq(e):   # (xp, act) for t, t+1, t+2; a blank gameweek t (no row, present around it) is 0 / 0
            if e in cur:
                a = cur[e]
            elif e in prev and e in later[0]:
                a = {"xp": 0.0, "act": 0.0, "blank": True}
            else:
                return None
            if e not in later[0] or e not in later[1]:
                return None
            return [(a["xp"], a["act"])] + [(l[e]["xp"], l[e]["act"]) for l in later]

        pool = {e: r for e, r in cur.items()}
        for e in prev:
            if e not in cur and e in later[0]:
                pool[e] = {**later[0][e], "blank": True}
        by_pos = {}
        for e, r in pool.items():
            if seq(e) is not None and r["price"] > 0:
                by_pos.setdefault(r["pos"], []).append(e)
        S = {e: seq(e) for ids in by_pos.values() for e in ids}
        val = lambda e: S[e][0][0] + NEXT_W * S[e][1][0]
        for _ in range(draws):
            squad = []
            for pos, k in (("GKP", 2), ("DEF", 5), ("MID", 5), ("FWD", 3)):
                ids = sorted(by_pos.get(pos, []), key=lambda e: -val(e))
                squad += rnd.sample(ids[:max(k + 2, len(ids) // 2)], min(k, len(ids)))
            sw = []
            for o in squad:
                for i in by_pos.get(pool[o]["pos"], []):
                    if i in squad or pool[i]["price"] > pool[o]["price"] + 1.0 or pool[i].get("blank"):
                        continue
                    sw.append((val(i) - val(o), o, i))
            sw.sort(reverse=True)
            if len(sw) < 2:
                continue
            used = {sw[0][1], sw[0][2]}
            hit = next((s for s in sw[1:] if s[1] not in used and s[2] not in used), None)   # best swap that is not the free one
            if not hit:
                continue
            v, o, i = hit
            pred3 = sum(S[i][k][0] - S[o][k][0] for k in range(3))
            real3 = sum(S[i][k][1] - S[o][k][1] for k in range(3))
            out.append({"t": t, "val": v, "pred3": pred3, "real3": real3, "blank": bool(pool[o].get("blank"))})
    return out


def stats(rows):
    n = len(rows)
    if not n:
        return "n=0"
    net = [r["real3"] - HIT for r in rows]
    m = sum(net) / n
    se = (sum((x - m) ** 2 for x in net) / max(1, n - 1) / n) ** 0.5
    return f"n={n:6} realised net {m:+.2f} (se {se:.2f})  predicted net {sum(r['pred3'] - HIT for r in rows) / n:+.2f}"


def main():
    for sn in SEASONS:
        try:
            rows = candidates(CD.rows_for(sn))
        except Exception as e:      # a season with no cached csv and no network
            print(sn, "skipped:", e)
            continue
        print(f"\n== {sn}: {len(rows)} hit candidates (second-best swap of a squad)")
        for name, f in (("current  value >= 5.5", lambda r: r["val"] >= ai_team.HIT_COST + 1.5),
                        ("owner    net3 >= 4.0", lambda r: r["pred3"] - HIT >= 4.0),
                        ("owner non-blank only", lambda r: r["pred3"] - HIT >= 4.0 and not r["blank"]),
                        ("never hit (baseline 0)", lambda r: False)):
            sel = [r for r in rows if f(r)]
            print(f"  {name:24} {stats(sel)}" if sel else f"  {name:24} n=0")
        print("  by predicted 3-gw net (pred3 - 4):")
        for lo, hi in ((-99, 0), (0, 2.5), (2.5, 4), (4, 6), (6, 9), (9, 99)):
            print(f"    [{lo:>4},{hi:>3})  {stats([r for r in rows if lo <= r['pred3'] - HIT < hi])}")
        bl = [r for r in rows if r["blank"]]
        print("  out player blank in t (flagged proxy):")
        for lo, hi in ((-99, 2.5), (2.5, 4), (4, 99)):
            print(f"    [{lo:>4},{hi:>3})  {stats([r for r in bl if lo <= r['pred3'] - HIT < hi])}")


if __name__ == "__main__":
    main()
