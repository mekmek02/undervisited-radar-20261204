"""Undervisited Radar forecaster.

Reads one snapshot of game records and ranks the eligible games
(under 25,000 visits) most likely to pass 100,000 visits within
the next 30 days.

Method, in short:
  * A one-day spike is not growth, so each daily series is capped
    at three times its own median before anything is measured.
  * The established games (25,000+ visits) reveal the kind of
    week: their median week-over-week drift separates a dead
    week (answer: empty list) from quiet, normal and viral ones.
  * Each eligible game gets a 30-day forecast: its recent daily
    level, grown at its own log-trend, with the growth rate
    scaled by staying power (favorites share) and decaying over
    the month.  Games are ranked by forecast final visits.
  * List length follows the week: few picks in a quiet week,
    up to ten in a viral one, and a pick must clear a forecast
    bar unless the list is still nearly empty.
"""

import json
import math
import os
import statistics
import sys

ELIGIBLE_LIMIT = 25000
BREAKOUT_TARGET = 100000
FORECAST_DAYS = 30

# Week regimes, from the established games' median drift.
EMPTY_DRIFT = 0.90      # below this, nothing breaks out
QUIET_DRIFT = 0.985     # below this, only a few break out
VIRAL_DRIFT = 1.10      # above this, more than ten break out

# Picks per regime and the growth multiplier each regime implies.
QUIET_PICKS = 2
NORMAL_PICKS = 7
VIRAL_PICKS = 10
QUIET_GROWTH = 0.85
VIRAL_GROWTH = 1.0

# A pick normally needs a forecast of at least this share of the
# breakout target; the first two picks are taken regardless so a
# week with breakouts never gets an empty answer.
FORECAST_BAR = 0.85
MIN_PICKS = 2


def effective_days(game):
    """Daily counts since release, oldest first.

    A game younger than the recorded window has zeros before its
    release day; those zeros are not data, so they are dropped.
    """
    daily = list(game.get("daily_visits") or [])
    age = game.get("days_since_release") or len(daily)
    if 0 < age < len(daily):
        daily = daily[-age:]
    return daily


def despiked(days):
    """Cap spike days at three times the series median.

    A single huge day that fades is the classic false breakout;
    capping keeps the level and trend honest without deleting
    the day outright.
    """
    nonzero = [d for d in days if d > 0]
    if not nonzero:
        return list(days)
    median = statistics.median(nonzero)
    cap = max(3.0 * median, median + 50.0)
    return [min(d, cap) for d in days]


def log_trend(days):
    """Least-squares slope of log(daily + 1), per day."""
    if len(days) < 3:
        return 0.0
    n = len(days)
    mean_x = (n - 1) / 2.0
    logs = [math.log(d + 1.0) for d in days]
    mean_y = sum(logs) / n
    numerator = 0.0
    denominator = 0.0
    for x, y in enumerate(logs):
        numerator += (x - mean_x) * (y - mean_y)
        denominator += (x - mean_x) ** 2
    if denominator == 0:
        return 0.0
    return numerator / denominator


def platform_drift(games):
    """Median week-over-week change of the established games.

    Established games are too big to break out, but their drift
    shows whether the whole platform is sinking, flat or rising.
    """
    ratios = []
    for game in games:
        if game.get("visits", 0) < ELIGIBLE_LIMIT:
            continue
        daily = game.get("daily_visits") or []
        if len(daily) < 14:
            continue
        first_week = sum(daily[:7])
        second_week = sum(daily[-7:])
        ratios.append(second_week / max(1, first_week))
    if not ratios:
        return 1.0
    return statistics.median(ratios)


def staying_power(game):
    """Favorites share as a multiplier around 1.

    A game whose visitors favorite it keeps growing longer.
    The square root keeps the effect gentle, and the result is
    clamped so one odd record cannot dominate the forecast.
    """
    visits = max(1, game.get("visits", 0))
    share = game.get("favorites", 0) / visits
    power = math.sqrt(share / 0.05) if share > 0 else 0.3
    return min(max(power, 0.3), 3.0)


def forecast_final_visits(game, growth_multiplier):
    """Projected total visits 30 days after the snapshot."""
    days = despiked(effective_days(game))
    if not days or max(days) <= 0:
        return 0.0

    recent = days[-3:]
    week = days[-7:]
    level = 0.7 * (sum(recent) / len(recent)) + 0.3 * (sum(week) / len(week))
    if level <= 0:
        return 0.0

    trend = log_trend(days)
    age = game.get("days_since_release") or len(days)
    if age < 7 and trend < 0:
        # A newborn's launch ramp is not a decline signal either;
        # a negative early trend is treated as no trend.
        trend = 0.0

    power = staying_power(game)
    rate = trend * power * growth_multiplier
    rate = min(max(rate, -0.05), 0.22)
    decay_days = 18.0 * power

    future = 0.0
    daily_level = level
    for day in range(1, FORECAST_DAYS + 1):
        if rate > 0:
            daily_rate = rate * math.exp(-day / decay_days)
        else:
            daily_rate = rate
        daily_level *= math.exp(daily_rate)
        future += daily_level
    return game.get("visits", 0) + future


def rank_games(snapshot):
    """Return the ranked list of game ids for one snapshot."""
    games = snapshot.get("games") or []
    drift = platform_drift(games)

    if drift < EMPTY_DRIFT:
        # A sinking platform: nothing reaches the target, and
        # the empty list is the only correct answer.
        return []
    if drift < QUIET_DRIFT:
        pick_limit, multiplier = QUIET_PICKS, QUIET_GROWTH
    elif drift < VIRAL_DRIFT:
        pick_limit, multiplier = NORMAL_PICKS, 1.0
    else:
        pick_limit, multiplier = VIRAL_PICKS, VIRAL_GROWTH

    eligible = [g for g in games if g.get("visits", 0) < ELIGIBLE_LIMIT]
    scored = [
        (forecast_final_visits(g, multiplier), g["id"])
        for g in eligible
        if isinstance(g.get("id"), str)
    ]
    # Highest forecast first; id order breaks ties so repeated
    # runs write identical bytes.
    scored.sort(key=lambda item: (-item[0], item[1]))

    picks = []
    for forecast, game_id in scored:
        if len(picks) >= pick_limit:
            break
        if forecast >= FORECAST_BAR * BREAKOUT_TARGET or len(picks) < MIN_PICKS:
            picks.append(game_id)
    return picks


def solve_file(input_path, output_path):
    with open(input_path, "r", encoding="utf-8-sig") as handle:
        snapshot = json.load(handle)
    answer = {"ranked": rank_games(snapshot)}
    output_dir = os.path.dirname(os.path.abspath(output_path))
    os.makedirs(output_dir, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as handle:
        handle.write(json.dumps(answer) + "\n")


def main(argv):
    if len(argv) >= 3:
        solve_file(argv[1], argv[2])
        return 0
    if os.path.isdir("/input"):
        os.makedirs("/output", exist_ok=True)
        for name in sorted(os.listdir("/input")):
            if name.endswith(".in"):
                solve_file(
                    os.path.join("/input", name),
                    os.path.join("/output", name[:-3] + ".out"),
                )
        return 0
    snapshot = json.load(sys.stdin)
    sys.stdout.write(json.dumps({"ranked": rank_games(snapshot)}) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
