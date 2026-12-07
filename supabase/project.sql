-- Project the database belongs to: one row with the name the app shows ("Welcome to Digital Twin Modeler @<name>").
-- Run once in the SQL editor of the project. When the app connects to this database (Settings → Project Settings →
-- Database) it takes the name from here, so every computer that connects shows the same project; renaming it in
-- Settings writes it back. Edit the row in the dashboard to rename it for everyone. Without the table, or with an
-- empty name, the app keeps the name saved on the computer (twin.json of the project, or the app's settings).
create table if not exists public.project (
  id         boolean primary key default true check (id),
  name       text,
  updated_at timestamptz not null default now()
);

alter table public.project enable row level security;
drop policy if exists "project is readable" on public.project;
create policy "project is readable" on public.project for select using (true);
drop policy if exists "project is named by the app" on public.project;
create policy "project is named by the app" on public.project for insert with check (id);
drop policy if exists "project is renamed by the app" on public.project;
create policy "project is renamed by the app" on public.project for update using (id) with check (id);

insert into public.project (id, name) values (true, null) on conflict (id) do nothing;
