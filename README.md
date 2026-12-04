# Undervisited Radar

![make.fun](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4.svg)
![rank](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/mekmek02/undervisited-radar-20261204/rank.svg)
![reward](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/mekmek02/undervisited-radar-20261204/reward.svg)

Ranks the small games (under 25,000 visits) likeliest to pass 100,000 visits
within 30 days of a snapshot, likeliest first, at most 10 picks.

## Run

Python 3.13, standard library only.

```sh
python3 main.py            # reads /input/*.in, writes /output/*.out
python3 main.py in.json out.json   # single snapshot, for local testing
```

Input is one snapshot JSON object with a `games` list; output is
`{"ranked": ["g123", ...]}`. An empty list is a valid answer.

## Approach

- **Week regime from established games.** The median ratio of second-half to
  first-half daily visits among games with at least 25,000 visits separates
  empty, quiet, normal and viral weeks. The regime sets the pick count
  (0 / 2 / 6 / 10), so an empty week gets an empty list.
- **30-day forecast per eligible game.** Recent daily level times a
  log-linear trend, with spike days capped near the game's own baseline. A
  huge peak that is already fading is forecast as a return to baseline, not
  as growth.
- **Staying power and launch discount.** The forecast is scaled by favorites
  share and average session length (weak quality penalised more than strong
  quality rewarded), and very young games are discounted because launch
  levels usually fade.
- Games are ranked by forecast divided by the visits still needed to reach
  100,000, with the game id as a deterministic tie-break.
