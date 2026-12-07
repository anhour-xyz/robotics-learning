# A failed run, for Q4.2

Use this only if none of your own runs failed: debugging your own agent is the point of Q4.2.

It is a sim run of the practice mission E2 (east half), made with the staff `loop.py`.
`check_run.py` fails it.

- `20261130-203514-f44596.json`: the run, saved by `run_mission.py` (the agent's side).
- `20261130-203514-f44596.jsonl`: the car log, written by the car-side service (the car's side).

```
rosrun agent check_run.py $(rospack find agent)/examples/failed_run/20261130-203514-f44596.json --details
```

Find the cause as Q4.2 asks.
