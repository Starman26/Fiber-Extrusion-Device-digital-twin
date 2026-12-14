-- Shared sessions: the host shares a live run (twin alone or with the FrED) through a link, viewers type their name
-- and watch it, view only. Run once in the SQL editor of the project. The live data itself goes through Realtime
-- Broadcast (channel "session:<code>"), not through these tables: they only record who watched which session.
--   sessions              one row per "Start sharing" of the host
--   session_participants  one row per viewer of a session
--   session_responses     one row per answer to "which failure is happening", written by the host once graded
-- The app has no sign-in, so the host proves itself with host_key: a secret made by its browser, never readable
-- through the API, that the functions below ask for.

create table if not exists public.sessions (
  id            uuid primary key default gen_random_uuid(),
  code          text not null unique check (code ~ '^[A-Z0-9]{4,12}$'),
  host_key      uuid not null,
  machine       text,
  source        text check (source in ('twin', 'fred')),
  experiment_id uuid,                       -- the saved run, once the host saves it (not written yet)
  peak_viewers  integer not null default 0,
  created_at    timestamptz not null default now(),
  ended_at      timestamptz
);

create table if not exists public.session_participants (
  id         uuid primary key default gen_random_uuid(),
  session_id uuid not null references public.sessions (id) on delete cascade,
  name       text not null check (char_length(name) between 1 and 40),
  joined_at  timestamptz not null default now(),
  left_at    timestamptz
);
create index if not exists session_participants_session on public.session_participants (session_id);

alter table public.sessions enable row level security;
alter table public.session_participants enable row level security;

-- host_key is write-only: every column but it can be read
revoke all on public.sessions from anon, authenticated;
grant select (id, code, machine, source, experiment_id, peak_viewers, created_at, ended_at) on public.sessions to anon, authenticated;
grant insert (id, code, host_key, machine, source) on public.sessions to anon, authenticated;

revoke all on public.session_participants from anon, authenticated;
grant select on public.session_participants to anon, authenticated;
grant insert (id, session_id, name) on public.session_participants to anon, authenticated;

drop policy if exists "sessions are readable" on public.sessions;
create policy "sessions are readable" on public.sessions for select using (true);
drop policy if exists "sessions are opened by the app" on public.sessions;
create policy "sessions are opened by the app" on public.sessions for insert with check (ended_at is null);

drop policy if exists "participants are readable" on public.session_participants;
create policy "participants are readable" on public.session_participants for select using (true);
drop policy if exists "viewers join an open session" on public.session_participants;
create policy "viewers join an open session" on public.session_participants for insert
  with check (exists (select 1 from public.sessions s where s.id = session_id and s.ended_at is null));

-- The host marks a viewer as here (left_at empty) or gone, from who is on the channel
create or replace function public.mark_participant(p_session uuid, p_host_key uuid, p_participant uuid, p_here boolean)
returns void language sql security definer set search_path = public as $$
  update public.session_participants p
     set left_at = case when p_here then null else now() end
   where p.id = p_participant and p.session_id = p_session
     and exists (select 1 from public.sessions s where s.id = p_session and s.host_key = p_host_key);
$$;

-- The host stops sharing: the session ends and whoever was still there leaves with it
create or replace function public.close_session(p_session uuid, p_host_key uuid, p_peak integer default 0)
returns void language sql security definer set search_path = public as $$
  update public.session_participants p
     set left_at = now()
   where p.session_id = p_session and p.left_at is null
     and exists (select 1 from public.sessions s where s.id = p_session and s.host_key = p_host_key);
  update public.sessions s
     set ended_at = coalesce(s.ended_at, now()), peak_viewers = greatest(s.peak_viewers, coalesce(p_peak, 0))
   where s.id = p_session and s.host_key = p_host_key;
$$;

grant execute on function public.mark_participant(uuid, uuid, uuid, boolean) to anon, authenticated;
grant execute on function public.close_session(uuid, uuid, integer) to anon, authenticated;

-- Answers to "which failure is happening". The host's app writes them, graded with the failure that was really on:
-- fault (the truth) must not be readable by viewers, so nobody reads this table through the API; the host reads its
-- own session with session_results().
create table if not exists public.session_responses (
  id             uuid primary key default gen_random_uuid(),
  session_id     uuid not null references public.sessions (id) on delete cascade,
  participant_id uuid,
  name           text,
  run            text,                      -- run of the host the failure belongs to
  fault_no       integer,                   -- number of the failure in that run
  fault          text,                      -- the failure that was on (twin/faults/catalog.py id)
  answer         text not null,             -- the failure the viewer chose
  correct        boolean,
  response_ms    integer,                   -- from the alarm on the viewer's screen to Confirm
  actions        jsonb not null default '[]'::jsonb,  -- [{t_ms, action}]: views and sidebar tabs opened, choices tried
  created_at     timestamptz not null default now()
);
create index if not exists session_responses_session on public.session_responses (session_id);

alter table public.session_responses enable row level security;
revoke all on public.session_responses from anon, authenticated;
grant insert on public.session_responses to anon, authenticated;
drop policy if exists "answers are recorded in an open session" on public.session_responses;
create policy "answers are recorded in an open session" on public.session_responses for insert
  with check (exists (select 1 from public.sessions s where s.id = session_id and s.ended_at is null));

create or replace function public.session_results(p_session uuid, p_host_key uuid)
returns setof public.session_responses language sql security definer set search_path = public as $$
  select r.* from public.session_responses r
   where r.session_id = p_session
     and exists (select 1 from public.sessions s where s.id = p_session and s.host_key = p_host_key)
   order by r.created_at;
$$;
grant execute on function public.session_results(uuid, uuid) to anon, authenticated;

-- Viewers per session:
--   select s.code, s.created_at, s.peak_viewers, count(p.id) as viewers
--     from sessions s left join session_participants p on p.session_id = s.id group by s.id order by s.created_at desc;
