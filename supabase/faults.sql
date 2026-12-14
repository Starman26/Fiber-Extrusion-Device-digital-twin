-- Fault catalog of the digital twin, editable from the Supabase dashboard (apps/scripts/faults_table.py reads it).
-- Run once in the SQL editor of the app's project (the one in apps/gui/.env.local). Rows replace or add to
-- twin/faults/catalog.py: "twin" lists [block, health parameter, value] triples the twin applies while the fault is
-- active; "physical" says the FrED 3.0 GUI can play it too (apps/fred3/python/twin/faults.py EFFECTS); "enabled" false
-- hides a fault without deleting it. The app and the twin fall back to the code catalog when the table is unreachable.
-- Then run faults_library.sql: it adds code, injection, signature, operator and mode and loads the fault library F1-F11.
create table if not exists public.faults (
  id         text primary key,
  "group"    text not null default 'Other',
  label      text not null,
  twin       jsonb not null default '[]'::jsonb,
  physical   boolean not null default false,
  enabled    boolean not null default true,
  sort       integer not null default 100,
  notes      text not null default '',
  created_at timestamptz not null default now()
);

alter table public.faults enable row level security;
drop policy if exists "faults are readable" on public.faults;
create policy "faults are readable" on public.faults for select using (true);

insert into public.faults (id, "group", label, twin, physical, sort) values
  ('heater_degraded',  'Thermal',     'Heater degraded (60 % power)',          '[["heater", "efficiency", 0.6]]',    true,  10),
  ('thermistor_drift', 'Thermal',     'Temperature sensor drift (+8 °C)',      '[["thermistor", "offset", 8.0]]',    true,  20),
  ('feed_slip',        'Extruder',    'Feed slip / starvation (30 % lost)',    '[["stepper", "step_loss", 0.3]]',    true,  30),
  ('nozzle_clog',      'Extruder',    'Partial nozzle clog (50 %)',            '[["nozzle", "clog", 0.5]]',          false, 40),
  ('bearing_wear',     'Winding',     'Take-up bearing wear (drive x0.65)',    '[["motor", "drive_gain", 0.65]]',    true,  50),
  ('encoder_missed',   'Winding',     'Encoder missing pulses (20 %)',         '[["encoder", "missed_counts", 0.2]]', true,  60),
  ('belt_slip',        'Winding',     'Belt slip (20 %)',                      '[["spool", "belt_slip", 0.2]]',      false, 70),
  ('fan_degraded',     'Cooling',     'Fan degraded (30 % airflow)',           '[["fans", "efficiency", 0.3]]',      true,  80),
  ('camera_bias',      'Measurement', 'Camera calibration offset (+0.05 mm)',  '[["camera", "bias", 0.05]]',         true,  90),
  ('camera_dropout',   'Measurement', 'Camera dropping frames (60 %)',         '[["camera", "dropout", 0.6]]',       true, 100)
on conflict (id) do nothing;

-- Results of agent workflows (apps/scripts/workflow_run.py): one row per run.
create table if not exists public.workflow_runs (
  id          text primary key,
  workflow    text not null,
  started_at  timestamptz not null default now(),
  fault       text,
  diagnosis   text,
  correct     boolean,
  provider    text,
  model       text,
  trigger_s   double precision,
  run         jsonb not null default '{}'::jsonb
);
alter table public.workflow_runs enable row level security;
drop policy if exists "workflow runs are readable" on public.workflow_runs;
create policy "workflow runs are readable" on public.workflow_runs for select using (true);
drop policy if exists "workflow runs are written by the app" on public.workflow_runs;
create policy "workflow runs are written by the app" on public.workflow_runs for insert with check (true);
