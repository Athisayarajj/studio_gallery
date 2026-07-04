-- Run this in the Supabase SQL editor (Project -> SQL Editor -> New query)

create extension if not exists "uuid-ossp";

create table if not exists events (
  id uuid primary key default uuid_generate_v4(),
  slug text unique not null,
  name text not null,
  event_date date,
  venue text,
  created_at timestamptz default now()
);

create table if not exists photos (
  id uuid primary key default uuid_generate_v4(),
  event_id uuid references events(id) on delete cascade,
  url text not null,
  storage_path text,
  category text default 'Candid',
  created_at timestamptz default now()
);

create index if not exists photos_event_id_idx on photos(event_id);
create index if not exists events_slug_idx on events(slug);

-- ---------------------------------------------------------------------
-- Storage bucket
-- ---------------------------------------------------------------------
-- Go to Supabase Dashboard -> Storage -> New bucket
--   Name:   event-photos
--   Public: yes  (guests need to load images without auth)
--
-- The Flask backend uses the SERVICE ROLE key for all writes, so no
-- Row Level Security policy is strictly required for the backend itself.
-- If you ever call Supabase directly from the browser, add RLS policies
-- restricting writes and keep reads public.
