#!/usr/bin/env python3
"""Undervisited Radar: rank eligible games (<25k visits) likeliest to pass
100k visits within 30 days. Offline, deterministic, stdlib only.

Reads each /input/<id>.in snapshot and writes /output/<id>.out as
{"ranked": [...]} with at most 10 ids (empty list for a dead week).

Model: a log-linear trend of daily visits (full 14 days, with recent-week
momentum) is projected 30 days with decaying growth, starting from a
spike-robust recent level. Staying power comes from the favorites share
and session length, which also stretch how long growth persists. A
one-day spike far above the typical day is penalised, and very new
launches are discounted for their thin history. The platform regime is
read from the median drift of established (>=25k) games: a strongly
falling platform means nothing breaks out (empty list); quiet, normal
and viral weeks get shorter or longer lists and weaker or stronger
growth.
"""
import json
import math
import os
import statistics
import sys


def log_slope(days):
    """Least-squares slope of log daily visits over nonzero days."""
    pts = [(i, math.log(max(v, 1.0))) for i, v in enumerate(days) if v > 0]
    if len(pts) < 2:
        return 0.0
    n = len(pts)
    mx = sum(p[0] for p in pts) / n
    my = sum(p[1] for p in pts) / n
    den = sum((p[0] - mx) ** 2 for p in pts)
    if den == 0:
        return 0.0
    return sum((p[0] - mx) * (p[1] - my) for p in pts) / den


def platform_drift(games):
    """Median last-7/first-7 daily-visits ratio of established games."""
    ratios = []
    for g in games:
        d = g.get("daily_visits") or []
        if g.get("visits", 0) >= 25000 and len(d) >= 14:
            ratios.append(sum(d[7:]) / max(sum(d[:7]), 1))
    if not ratios:  # tiny example snapshot: fall back to all games
        for g in games:
            d = g.get("daily_visits") or []
            if len(d) >= 4:
                half = len(d) // 2
                ratios.append(sum(d[half:]) / max(sum(d[:half]), 1))
    return statistics.median(ratios) if ratios else 1.0


def score_game(g, drift):
    d = [float(v) for v in (g.get("daily_visits") or [])]
    if not d:
        return -1e18
    visits = float(g.get("visits", 0))
    age = float(g.get("days_since_release", 99))
    # Spike-robust current level: blend of median and mean of last 3 days.
    last3 = d[-3:]
    level = 0.5 * statistics.median(last3) + 0.5 * (sum(last3) / len(last3))
    if age <= 2:
        level = max(level, d[-1] * 0.9)
    level = max(level, 1.0)
    # Trend over the full window plus recent-week momentum.
    slope = 0.85 * log_slope(d) + 0.15 * log_slope(d[-7:])
    # Staying power: favorites share and session length (log-scaled).
    fav_share = g.get("favorites", 0) / max(visits, 1.0)
    quality = 0.4 * math.log(max(fav_share, 0.002) / 0.05) \
        + 0.7 * math.log(max(float(g.get("avg_session_min", 1)), 1.0) / 12.0)
    # One-day spike penalty: a peak far above the typical day fades fast.
    nonzero = [v for v in d if v > 0]
    spike = max(d) / max(statistics.median(nonzero), 1.0) if nonzero else 9.0
    spike_pen = 1.4 * max(0.0, math.log(spike / 2.2))
    # Effective daily log-growth: trend persisted with decay, stretched by
    # quality, lifted or dragged by the platform regime.
    growth = max(-0.06, min(0.25, slope)) * 0.8 * (1.0 + 0.3 * quality) \
        + 0.6 * (drift - 1.0)
    growth = max(-0.08, min(0.30, growth))
    total = visits
    cur = level
    for t in range(30):
        cur *= math.exp(growth * (0.96 ** t))
        total += cur
    new_pen = 0.6 if age <= 4 else 0.0
    return math.log(max(total, 1.0)) + quality - spike_pen - new_pen \
        + 0.15 * math.log(max(age, 1.0) / 20.0)


def rank(snapshot):
    games = snapshot.get("games") or []
    drift = platform_drift(games)
    # A strongly falling platform: nothing breaks out, empty list wins.
    if len(games) >= 50 and drift < 0.90:
        return []
    eligible = [g for g in games if g.get("visits", 0) < 25000 and g.get("id")]
    eligible.sort(key=lambda g: (-score_game(g, drift), str(g["id"])))
    if len(games) < 50:
        keep = 10  # the brief's tiny example: name the eligible riser
    elif drift < 0.985:
        keep = 4   # quiet week: 2-4 breakouts
    elif drift < 1.10:
        keep = 7   # normal week: 4-8 breakouts
    else:
        keep = 10  # viral week: 11-18 breakouts
    return [str(g["id"]) for g in eligible[:keep]]


def main():
    if len(sys.argv) >= 3:  # local testing: main.py <input> <output>
        pairs = [(sys.argv[1], sys.argv[2])]
    else:
        os.makedirs("/output", exist_ok=True)
        pairs = []
        if os.path.isdir("/input"):
            for name in sorted(os.listdir("/input")):
                if name.endswith(".in"):
                    pairs.append(("/input/" + name,
                                  "/output/" + name[:-3] + ".out"))
    for src, dst in pairs:
        try:
            with open(src, "r", encoding="utf-8-sig") as fh:
                ranked = rank(json.load(fh))
        except Exception:
            ranked = []
        with open(dst, "w", encoding="utf-8") as fh:
            fh.write(json.dumps({"ranked": ranked}) + "\n")


if __name__ == "__main__":
    main()
