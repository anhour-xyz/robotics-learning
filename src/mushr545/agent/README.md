# agent: Final Project, An Agent That Drives

A language model drives the MuSHR car through a mission by calling tools
(`go_to`, `look`, `avoid`, `reopen`, `report`) one at a time. The car side
(`agent_service`) plans with your `planning` package and drives with your
`control` package. The project handout has the full instructions; this file is
a quick reference.

## Setup

Clone this repository into your course workspace and build:

```
cd ~/mushr_ws/src/mushr545
git clone https://github.com/EE545/agent.git agent
cd ~/mushr_ws && catkin build
source ~/mushr_ws/devel/setup.bash
```

The model server is reached through `AGENT_MODEL_URL` and `AGENT_API_KEY`,
which a login shell on a course laptop sets for you. Check it with:

```
curl -s -H "Authorization: Bearer $AGENT_API_KEY" http://127.0.0.1:8000/v1/models
```

## Where your code goes

Everything you write is in `src/agent/loop.py`, between `# BEGIN QUESTION x.y`
and `# END QUESTION x.y`. Replace the `"*** REPLACE THIS LINE ***"` lines.

| Question | What | Test |
|---|---|---|
| Q1.1 | `parse_reply` | `python3 test/test_loop.py ParseReply` |
| Q1.2 | `execute` | `python3 test/test_loop.py Execute` |
| Q1.3 | `run_mission` | `python3 test/test_loop.py RunMission` |
| Q2.1 | the repeat guard in `Guards.refuse` | `python3 test/test_loop.py RepeatGuard` |
| Q2.2 | the look guard in `Guards` | `python3 test/test_loop.py LookGuard` |
| Q3.1 | `READ_PROMPT` (starts as `STARTER_READ_PROMPT`) | `scripts/floor_reads.py` |
| Q3.2 | `COMMON_RULES` (starts as `STARTER_RULES`) | `scripts/run_eval.py` |

Run all the tests with `python3 -m unittest discover -s test`.

## Useful commands

```
# every mission in a set, several times, against the fake car
python3 scripts/run_eval.py --set main --world fake --repeats 5 --out results/main.jsonl

# one mission on the car or in the sim (start car.launch or sim.launch first)
python3 scripts/run_mission.py --start A "Look for a sign here before you leave. ..."

# check a saved run against the mission's rules
python3 scripts/check_run.py runs/<id>.json

# lay out a practice mission on the floor, or start your own mission file
python3 scripts/mission_setup.py W1
python3 scripts/mission_setup.py W1 --save my_mission.yaml
```
