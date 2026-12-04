# Undervisited Radar

[![make.fun](https://img.shields.io/badge/make.fun-u--janzen--madsen--2--undervisited--radar--rank--the--next--3384a9d4-blue)](https://make.fun/competitions/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)

Offline Python (stdlib only) entry for the make.fun bounty
`u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4`.

`main.py` reads each `/input/<id>.in` snapshot and writes
`/output/<id>.out` as `{"ranked": [...]}`: at most 10 game ids under
25,000 visits, likeliest first to pass 100,000 visits within 30 days.
A dead week (platform drifting strongly down) gets an empty list.

Model: log-linear trend of daily visits with recent momentum, projected
30 days with decaying growth from a spike-robust recent level; quality
from favorites share and session length; one-day spike penalty; list
length and growth strength follow the platform regime read from
established games' median drift.
