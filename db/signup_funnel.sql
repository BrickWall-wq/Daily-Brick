-- Sign-up funnel (Carel, 22 Dec 2026)
-- Counts how far first-time visitors get: opened the site -> tapped to make a brick -> saw the place screen ->
-- tapped "Place my brick" -> saw the sign-up form -> pressed Sign up -> (asked to confirm email) -> account made -> first brick.
-- Anonymous: each phone gets a random id in its own browser storage; no names, emails or IP addresses are stored.
-- Additive: one new table (no direct access) and two functions.

create table if not exists public.funnel_steps (
  id bigserial primary key,
  device text not null,                 -- random id made in the visitor's browser
  step text not null,
  src text not null default 'direct',   -- where the visitor came from (same values as visits.src)
  day date not null default (now() at time zone 'Africa/Johannesburg')::date,
  created_at timestamptz not null default now(),
  unique (device, step, day)
);
alter table public.funnel_steps enable row level security;   -- no policies: only the functions below can touch it

create or replace function public.log_step(p_device text, p_step text, p_src text default null)
returns void language sql security definer set search_path = public as $$
  insert into public.funnel_steps (device, step, src)
  select left(regexp_replace(coalesce(p_device, ''), '[^a-zA-Z0-9-]', '', 'g'), 40), p_step, public.norm_src(p_src)
  where p_step in ('open', 'welcome_tap', 'place_view', 'place_tap', 'signup_view', 'signup_submit', 'signup_email', 'signup_error', 'account', 'first_brick')
    and length(coalesce(p_device, '')) >= 8
  on conflict do nothing;
$$;
grant execute on function public.log_step(text, text, text) to anon, authenticated;

-- owner only: unique phones per step over the last p_days days, overall and per source
create or replace function public.owner_funnel(p_days int default 7)
returns jsonb language plpgsql stable security definer set search_path = public as $$
begin
  if not exists (select 1 from public.profiles where id = auth.uid() and is_admin) then
    raise exception 'Only the owner can see this';
  end if;
  return (select coalesce(jsonb_agg(jsonb_build_object('step', step, 'src', src, 'phones', n)), '[]'::jsonb) from (
    select step, src, count(distinct device) n from public.funnel_steps
    where day > (now() at time zone 'Africa/Johannesburg')::date - p_days group by 1, 2) x);
end $$;
