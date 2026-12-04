#!/usr/bin/env python3
"""Undervisited Radar: rank small games likeliest to pass 100k visits in 30 days.

Approach
--------
1. Read the platform regime from established games (>=25k visits): the median
   ratio of their second-half to first-half daily visits. A median (not a sum)
   keeps a few huge growers from hiding the drift of the typical game. The
   regime decides how many picks to make, including an empty list for a week
   where nothing is expected to break out.
2. For every eligible game (<25k visits), forecast the next 30 days of visits
   from its recent level and its log-linear daily trend, after capping spike
   days. A one-day spike that is already fading is treated as a return to the
   game's baseline instead of as growth.
3. Scale the forecast by a staying-power factor from the favorites share and
   the average session length (low quality is penalised more than high
   quality is rewarded), and discount very young games, whose launch level
   usually fades. Rank by forecast divided by the visits still needed.
"""

import json
import math
import os
import statistics
import sys

ELIGIBLE_LIMIT = 25_000
TARGET = 100_000

# Regime thresholds on the median established-game drift, and pick counts.
NONE_BELOW = 0.89
QUIET_BELOW = 0.985
NORMAL_BELOW = 1.11
PICKS = {"none": 0, "quiet": 2, "normal": 6, "viral": 10}

# Forecast tuning. A sensitivity sweep over the practice snapshots favoured
# a slightly lower slope cap with slower growth decay, and a stronger
# discount for one-day-old launches, over the first values tried here; the
# neighbouring settings scored within a few hundredths of each other, so
# these are the middle of a stable plateau rather than a sharp optimum.
SLOPE_CAP = 0.11
GROWTH_DECAY = 0.99
YOUNG_BASE = 0.45
LAUNCH_SLOPE = {"none": 0.02, "quiet": 0.05, "normal": 0.09, "viral": 0.13}


def median(values):
    return statistics.median(values) if values else 0.0


def platform_regime(games):
    """Classify the week from the typical established game's drift."""
    ratios = []
    for game in games:
        daily = game.get("daily_visits") or []
        if game.get("visits", 0) >= ELIGIBLE_LIMIT and len(daily) >= 4:
            half = len(daily) // 2
            first = sum(daily[:half])
            second = sum(daily[half:])
            if first > 0:
                ratios.append(second / first)
    if len(ratios) < 10:
        return "small"
    drift = median(ratios)
    if drift < NONE_BELOW:
        return "none"
    if drift < QUIET_BELOW:
        return "quiet"
    if drift < NORMAL_BELOW:
        return "normal"
    return "viral"


def log_slope(points):
    """Least-squares slope of (day, log visits) points."""
    if len(points) < 3:
        return 0.0
    n = len(points)
    mean_x = sum(p[0] for p in points) / n
    mean_y = sum(p[1] for p in points) / n
    denom = sum((p[0] - mean_x) ** 2 for p in points)
    if denom == 0:
        return 0.0
    return sum((p[0] - mean_x) * (p[1] - mean_y) for p in points) / denom


def level_and_slope(game, regime):
    """Recent daily level and daily log-growth, with spike handling."""
    daily = [float(v) for v in (game.get("daily_visits") or [])]
    nonzero = [v for v in daily if v > 0]
    if not nonzero:
        return 0.0, 0.0
    age = game.get("days_since_release") or len(nonzero)

    # Baseline from the lower part of the series, so a spike tail cannot
    # inflate it; cap every day near that baseline before trending.
    ordered = sorted(nonzero)
    baseline = median(ordered[: max(1, int(len(ordered) * 0.6))])
    cap = max(3.0 * baseline, baseline + 250.0)
    cleaned = [min(v, cap) for v in daily]

    # A huge peak that has already fallen back is a fading spike, not growth:
    # forecast from near the baseline with a slightly negative trend.
    peak = max(daily)
    peak_at = daily.index(peak)
    others = [v for i, v in enumerate(daily) if i != peak_at and v > 0]
    if age > 4 and others and peak >= 800 and peak >= 4.0 * median(others):
        after = daily[peak_at + 1 :]
        if not after or after[-1] < 0.75 * peak:
            level = min(sum(cleaned[-3:]) / 3.0, 1.6 * baseline + 50.0)
            return level, -0.02

    if age == 1:
        # One day of history: use its level and a regime-based launch prior.
        return daily[-1], LAUNCH_SLOPE.get(regime, 0.05)
    if age <= 3:
        recent = nonzero[-2:]
        level = sum(recent) / len(recent)
        raw = log_slope(
            [(i, math.log(v + 5.0)) for i, v in enumerate(cleaned) if v > 0]
        )
        prior = LAUNCH_SLOPE.get(regime, 0.05) - 0.02
        return level, 0.5 * raw + 0.5 * prior

    level = sum(cleaned[-3:]) / 3.0
    whole = log_slope(
        [(i, math.log(v + 5.0)) for i, v in enumerate(cleaned) if v > 0]
    )
    recent = log_slope(
        [
            (i, math.log(v + 5.0))
            for i, v in enumerate(cleaned)
            if v > 0 and i >= len(cleaned) // 2
        ]
    )
    return level, 0.6 * whole + 0.4 * recent


def quality_factor(game):
    """Staying power from favorites share and session length.

    Centred on a 5% favorites share and a 13-minute session. The penalty for
    weak quality is steeper than the reward for strong quality, because a
    huge session length alone does not make a small game break out.
    """
    visits = max(1, game.get("visits", 0))
    share = max(game.get("favorites", 0) / visits, 0.002)
    session = max(game.get("avg_session_min") or 0.0, 0.5)
    raw = (share / 0.05) ** 0.5 * (session / 13.0) ** 0.35
    raw = max(0.4, min(1.6, raw))
    return raw**1.5 if raw < 1.0 else raw**0.6, raw


def forecast(game, regime):
    """Expected visits over the next 30 days."""
    level, slope = level_and_slope(game, regime)
    if level <= 0:
        return 0.0
    slope = max(-0.06, min(SLOPE_CAP, slope))
    daily_growth = math.exp(slope) - 1.0
    total = 0.0
    current = level
    for day in range(30):
        current *= 1.0 + daily_growth * (GROWTH_DECAY**day)
        total += current

    quality, raw_quality = quality_factor(game)
    total *= quality

    # Very young games usually fade from their launch level; discount them,
    # less so when their staying-power signals are strong.
    age = game.get("days_since_release") or 99
    if age <= 4:
        discount = YOUNG_BASE + 0.12 * (age - 1)
        if raw_quality > 1.15:
            discount += 0.18
        total *= min(1.0, discount)
    return total


def rank(snapshot):
    games = snapshot.get("games") or []
    regime = platform_regime(games)
    eligible = [g for g in games if g.get("visits", 0) < ELIGIBLE_LIMIT]
    scored = []
    for game in eligible:
        needed = TARGET - game.get("visits", 0)
        ratio = forecast(game, regime) / needed if needed > 0 else 0.0
        scored.append((ratio, game["id"]))
    # Deterministic: best ratio first, id as the tie-break.
    scored.sort(key=lambda item: (-item[0], item[1]))

    if regime == "small":
        # Too few established games to read a regime (the brief's example):
        # name the single likeliest eligible game.
        return [scored[0][1]] if scored else []
    count = PICKS[regime]
    return [game_id for _, game_id in scored[:count]]


def solve_file(input_path, output_path):
    with open(input_path, "r", encoding="utf-8-sig") as handle:
        snapshot = json.load(handle)
    answer = {"ranked": rank(snapshot)}
    directory = os.path.dirname(os.path.abspath(output_path))
    os.makedirs(directory, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as handle:
        handle.write(json.dumps(answer) + "\n")


def main(argv):
    if len(argv) >= 3:
        solve_file(argv[1], argv[2])
        return 0
    if len(argv) == 2:
        solve_file(argv[1], "/output/" + os.path.splitext(os.path.basename(argv[1]))[0] + ".out")
        return 0
    # Grader layout: every /input/<id>.in gets an /output/<id>.out.
    if os.path.isdir("/input"):
        for name in sorted(os.listdir("/input")):
            if name.endswith(".in"):
                solve_file(
                    os.path.join("/input", name),
                    os.path.join("/output", name[: -len(".in")] + ".out"),
                )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
