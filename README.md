# Undervisited Radar

[![make.fun](https://img.shields.io/badge/make.fun-u--janzen--madsen--2--undervisited--radar--rank--the--next--3384a9d4-blue)](https://make.fun/competitions/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)

Offline Python forecaster for the make.fun Undervisited Radar bounty.
It reads one snapshot from `/input/<id>.in`, ranks at most 10 eligible
games (under 25,000 visits) most likely to pass 100,000 visits within
30 days, and writes `{"ranked": [...]}` to `/output/<id>.out`.

Model: log-linear trend of daily visits plus recent momentum, shrunk
and decayed over the 30-day horizon; staying power from favorite share
and session length; penalties for one-day spikes. Platform drift from
established games gates weak weeks to an empty list and sizes the
shortlist. Deterministic, standard library only, no network.
