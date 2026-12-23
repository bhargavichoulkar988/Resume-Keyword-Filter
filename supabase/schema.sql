-- Run this in your Supabase SQL editor. The backend must use a server-side
-- service-role key; do not put that key in the frontend.

create table if not exists public.resumes (
  id uuid default gen_random_uuid() primary key,
  filename text not null,
  extracted_text text,
  score numeric default 0,
  matched_keywords text[],
  uploaded_at timestamp with time zone default now()
);

alter table public.resumes enable row level security;

insert into storage.buckets (id, name, public)
values ('resumes', 'resumes', false)
on conflict (id) do update set public = false;

drop policy if exists "Allow uploads" on storage.objects;
drop policy if exists "Allow reads" on storage.objects;
drop policy if exists "Server-side resume uploads" on storage.objects;
drop policy if exists "Server-side resume reads" on storage.objects;

create policy "Server-side resume uploads" on storage.objects
  for insert to service_role
  with check (bucket_id = 'resumes');

create policy "Server-side resume reads" on storage.objects
  for select to service_role
  using (bucket_id = 'resumes');
