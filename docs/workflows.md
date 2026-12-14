# Faults and agent workflows

## The fault list

The faults the twin can play (and the FrED 3.0 GUI can reproduce) come from one list that three places read: the
Digital Twin panel of the app ("Send failure"), the shadow twin (`fault` command) and the agent workflows below. The
list lives in two layers:

- `twin/faults/catalog.py` — the code catalog that ships with `fred-twin`. Each entry sets block health values while
  the fault is active (`("stepper", "step_loss", 0.3)`), and says whether the machine side can play it too.
- the Supabase table `faults` — the editable copy. Run `supabase/faults.sql` once in the SQL editor of the project
  the app uses (the one in `apps/gui/.env.local`): it creates the table, seeds it with the ten catalog faults and
  creates `workflow_runs` for the workflows. From then on you add, edit, disable (`enabled = false`) or delete faults
  in the Supabase dashboard; the app shows the table on its next request.

`apps/scripts/faults_table.py` merges the two: it reads the table (the code catalog when Supabase is not configured
or the table does not answer), drops the rows whose `twin` entries name a block or health parameter the open
project's graph does not have (`skipped` in its answer), keeps `physical` only for ids the FrED 3.0 GUI implements
(`EFFECTS` in `apps/fred3/python/twin/faults.py`), and writes `outputs/faults.json`. The app serves it at
`GET /api/faults` and hands the file to every twin process it starts through `TWIN_FAULTS_FILE`, so the shadow twin
and the playback use the same ids as the panel. A `pip install fred-twin` without the app keeps the code catalog.

A row of the table:

| column | meaning |
| --- | --- |
| `id` | the fault id the twin, the machine and the agent use (`feed_slip`) |
| `group`, `label` | shown in the app and told to the agent |
| `twin` | `[["block", "health parameter", value], ...]` applied while the fault is active |
| `physical` | the FrED 3.0 GUI reproduces it (only ids in its `EFFECTS` count) |
| `enabled`, `sort`, `notes` | hide without deleting, order, free text (shown as the fault's effect) |

## Agent workflows

A workflow is a JSON file that says how a run on the FrED goes and what the agent is told: connect the machine to the
twin, send the inputs, wait for steady state, inject a fault, wait for a trigger, hand the agent a message ("something
failed, identify it and propose a fix") with the information blocks you choose, evaluate the answer, stop. The schema
is `apps/scripts/workflow.py` (`validate()` lists every problem), the runner is `apps/scripts/workflow_run.py`, the
first example is `examples/workflows/feed_slip_fake.json`.

### In the app

AI → Workflows draws the open workflow as a line of steps on a canvas. Click a step to edit it in the panel on the
right (each step type has its own fields: setpoints, loops, the fault from the fault list, the trigger, the agent's
message and the information blocks it gets), `+` between two steps opens the palette of step types, `×` removes a
step and dragging a step onto a connector moves it. The toolbar picks the machine, the provider (only the ones with
a saved key, plus Fake) and the model. Save writes `workflows/<name>.json` in the open project; the examples are
read-only and Save a copy puts one in the project. Run starts `workflow_run.py`: the steps turn amber while they run
and green when done, the log below shows each event in words, and the verdict (injected fault, the agent's answer,
trigger latency) appears at the end. Stop aborts the run and still stops what it started on the machine. Past runs
lists `outputs/workflows/runs/*/run.json`.

### From a terminal

```powershell
# terminal 1: the fake FrED 3.0 (or a real one on the network)
cd apps\fred3; python main.py --fake
# terminal 2
python apps\scripts\workflow_run.py examples\workflows\feed_slip_fake.json
```

The runner prints one JSON line per event and ends in `outputs/workflows/<stamp>_<name>/run.json` (the prompt the
agent received, its answer, the injected fault with its real start and end, the trigger, the verdict) next to the
shadow CSV of the run (`outputs/workflows/runs/` by default, `--out` to change it); with Supabase configured it also
inserts a row in `workflow_runs`. `{"cmd": "stop"}` on its stdin aborts the run the same way the app's Stop does.

Steps, in the order they usually go:

| type | keys | what happens |
| --- | --- | --- |
| `connect` | `host`, `port`, `permit` | starts `python -m twin.shadow --host`, opens a second link socket, asks the FrED for permission (`{"control": true, "faults": true}`) |
| `set` | `values` | setpoints (`target_temperature_C`, `extrusion_motor_rpm`, `motor_setpoint_rpm`, `fan_duty_pct`, `target_diameter_mm`), through the twin |
| `loops` | `on`, `max_s` | starts loops in the machine's order (`fans`, `temperature`, `spooler`, `extruder`); the FrED refuses the extruder on a cold nozzle |
| `wait` | `seconds`, `until {column, min/max}`, `steady {column, band, for_s}`, `max_s` | time, a threshold, or a signal that stays inside a band (put an `until` on the diameter before a `steady` one: no fiber is a steady zero) |
| `phase` | `phase`, `note` | marks `extrusion_ok`, `fiber_broke`, ... in both recordings |
| `inject` | `fault`, `after_s`, `jitter_s`, `duration_s`, `twin`, `physical` | queues the fault; it starts `after_s ± jitter_s` later and ends by itself |
| `trigger` | `after_fault_s`, `anomaly {column, threshold, hold_s}`, `timeout_s` | waits for whichever comes first: seconds after the fault really started, a residual above a threshold, or the timeout |
| `agent` | `message`, `info`, `window_s`, `agents`, `per_provider` | `info` picks the blocks: `telemetry_window`, `twin_residuals`, `fault_catalog`, `machine_info`, `inputs`; `agents` (up to 30) are asked at once on the same rows, each `{agent, provider, model, label, ...}` |
| `act` | `mode` (`propose`, `apply`, `none`), `allowed` | `apply` sends the setpoints the agent put in `action.set`, only the allowed ones |
| `evaluate` | | `correct` = the fault the agent named is the injected one; detection latency from the trigger |
| `disconnect` | `stop_machine` | stops what the workflow started on the FrED (also after an error) |

The agent never sees the injected fault, the `fault*` columns, the IG columns or the labels: `workflow_run.py` builds
its context only from the blocks the step lists. `agent.provider` is one of the providers whose key is saved in the
app (`anthropic`, `openai`, `google`, `xai`, `deepseek`, `qwen`, `mistral`, `moonshot`, `local`) or `fake`, which
answers a fixed JSON so a workflow can be rehearsed without a model (`TWIN_FAKE_FAULT` picks what it claims). The
model is asked for one JSON object: `{"fault", "confidence", "evidence", "action": {"text", "set"}}`.

### Agent skeletons

An agent of a workflow can name a skeleton (`"agent": "twin_tools"`): an architecture without its model, kept as
`agents/<id>.json` in the project (then `examples/agents/`) and edited in AI → Agents. The workflow only adds the
provider and the model, so one step can run the five example architectures with several LLMs each. The schema is
`apps/scripts/agent_skeleton.py`:

| key | what it sets |
| --- | --- |
| `name`, `description` | how the Agents tab and the run show it |
| `system` | role and method, put before the fixed answer format |
| `message`, `info`, `window_s` | what the trigger tells it and the blocks of its first message (empty: the step's) |
| `rag` `{folder, k, mode}` | text files of a folder (`.md`, `.txt`, `.json`, `.csv`; names starting with `_` skipped) searched with BM25 (`apps/scripts/rag.py`); `context` puts the best `k` chunks in the first message, `tool` gives it `search_knowledge` |
| `tools` `{physical, dt, image}` | `physical`: `machine_columns`, `machine_rows`; `dt`: `twin_residuals`, `twin_rows`; `image` waits for camera frames in the runs |
| `max_steps` | model turns with tools before it must answer (1..20) |

With tools the agent runs in a LangChain loop (`apps/scripts/agent_loop.py`, `bind_tools` as in ORION's llm factory,
with the keys saved in this app). Every tool reads the rows frozen at the trigger and never the `fault*`, label,
phase or IG columns. `run.json` keeps each agent's prompt, tool calls and answer; the verdict lists its architecture
and how many calls it made. `knowledge/fred/` is the example agents' knowledge folder, empty until you fill it.

What is not there yet: batch runs over several faults and repetitions, branches (a step that depends on the
agent's answer), and image tools.
