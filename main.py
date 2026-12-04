#!/usr/bin/env python3
"""Undervisited Radar: rank games under 25k visits likeliest to pass 100k
within 30 days. Offline, deterministic, standard library only.

Reads /input/<id>.in, writes {"ranked": [...]} to /output/<id>.out.
Optional argv[1]/argv[2] override the paths for local testing.

Model: for each eligible game, fit a log-linear trend to its daily
visits (full history blended with the last week for momentum), cap and
scale that growth by staying power (favorite share + session length),
then project 30 days with the growth decaying at a 24-day half-life.
One-day spikes are penalised so a fading spike does not outrank steady
growth. The platform drift (median trend of established games) sizes
the shortlist and gates weak weeks to an empty list.
"""
import json
import math
import os
import statistics
import sys

ELIGIBLE_LIMIT = 25000
TARGET = 100000
HORIZON = 30


def log_slope(daily, pad=20.0):
    """Least-squares slope of log(daily + pad); 0 for short series."""
    if len(daily) < 3:
        return 0.0
    xs = list(range(len(daily)))
    ys = [math.log(v + pad) for v in daily]
    mx = statistics.mean(xs)
    my = statistics.mean(ys)
    den = sum((x - mx) ** 2 for x in xs)
    if den == 0:
        return 0.0
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / den


def history(game):
    """Daily visits since release (leading pre-release zeros dropped)."""
    daily = list(game.get("daily_visits") or [])
    age = int(game.get("days_since_release") or len(daily))
    if 0 < age < len(daily):
        daily = daily[-age:]
    return daily


def platform_drift(games):
    """Median trend of established games: the week's overall direction."""
    slopes = [log_slope(history(g)) for g in games
              if int(g.get("visits") or 0) >= ELIGIBLE_LIMIT]
    if len(slopes) < 10:
        return 0.0
    return statistics.median(slopes)


def game_score(game, drift):
    """Log of projected 30-day total over target, minus spike penalties."""
    daily = history(game)
    if not daily:
        return -99.0
    visits = int(game.get("visits") or 0)
    trend = 0.6 * log_slope(daily) + 0.4 * log_slope(daily[-7:])
    fav_share = (game.get("favorites") or 0) / max(visits, 1)
    quality = (fav_share - 0.05) * 8.0 + ((game.get("avg_session_min") or 13) - 13) / 25.0
    growth = min(max(trend, -0.03), 0.10)
    growth *= max(0.35, min(1.5, 1.0 + 0.5 * quality))
    level = statistics.mean(daily[-3:])
    future = 0.0
    for day in range(1, HORIZON + 1):
        level *= math.exp(growth * 0.5 ** (day / 24.0) + drift * 0.5)
        future += level
    score = math.log((visits + future) / TARGET)
    last_week = daily[-7:]
    spike = max(last_week) / max(statistics.median(last_week), 1)
    score -= 0.6 * max(0.0, math.log(spike / 2.2))
    if len(daily) >= 4:
        last_jump = daily[-1] / max(statistics.mean(daily[-4:-1]), 1)
        score -= 0.3 * max(0.0, math.log(last_jump / 2.5))
    return score


def rank(games):
    drift = platform_drift(games)
    if drift < -0.016:
        return []  # a week where nothing breaks out
    scored = []
    for game in games:
        if int(game.get("visits") or 0) < ELIGIBLE_LIMIT:
            scored.append((game_score(game, drift), str(game.get("id"))))
    scored.sort(key=lambda item: (-item[0], item[1]))
    if drift > 0.012:
        limit = 10  # viral week
    elif drift > -0.005:
        limit = 5  # normal week
    else:
        limit = 3  # quiet week
    picks = []
    for score, gid in scored:
        if score <= -0.3 or len(picks) >= limit:
            break
        if gid and gid != "None" and gid not in picks:
            picks.append(gid)
    return picks[:10]


def main(argv):
    if len(argv) >= 3:
        in_path, out_path = argv[1], argv[2]
    else:
        names = sorted(n for n in os.listdir("/input") if n.endswith(".in"))
        in_path = os.path.join("/input", names[0])
        out_path = os.path.join("/output", names[0][:-3] + ".out")
    with open(in_path, "r", encoding="utf-8-sig") as fh:
        snapshot = json.load(fh)
    ranked = rank(snapshot.get("games") or [])
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write(json.dumps({"ranked": ranked}) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
