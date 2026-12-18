-- Business challenges (18 Dec 2026)
-- Two businesses challenge each other. The owner creates a challenge (two names, how many days, the prize) in the
-- owner dashboard; each side gets its own link (daily-brick.com/?team=<slug>). Anyone who opens a side's link (or taps
-- "Build for ...") joins that side for the whole challenge and can't switch. A side scores one point for every day one
-- of its people places a brick during the challenge (at most one point per person per day, gift bricks don't count),
-- so a business can't buy a win: it has to bring real people back every day. Joining late still counts the person's
-- bricks from the start of the challenge. Most points when it ends wins; the owner hands out the prize.
-- Additive: three new tables (closed to the app; all access goes through the functions below), four new functions.

create table if not exists public.challenges (
  id bigserial primary key,
  name_a text not null,
  name_b text not null,
  prize text,
  starts_at timestamptz not null default now(),
  ends_at timestamptz not null,
  removed boolean not null default false,
  created_at timestamptz not null default now()
);
create table if not exists public.challenge_teams (
  slug text primary key,
  challenge_id bigint not null references public.challenges(id) on delete cascade,
  side text not null check (side in ('a', 'b')),
  unique (challenge_id, side)
);
create table if not exists public.challenge_members (
  challenge_id bigint not null references public.challenges(id) on delete cascade,
  user_id uuid not null references public.profiles(id) on delete cascade,
  side text not null check (side in ('a', 'b')),
  joined_at timestamptz not null default now(),
  primary key (challenge_id, user_id)
);
alter table public.challenges enable row level security;
alter table public.challenge_teams enable row level security;
alter table public.challenge_members enable row level security;
revoke all on public.challenges, public.challenge_teams, public.challenge_members from anon, authenticated;

-- a link-friendly name, unique across every side of every challenge
create or replace function public._challenge_slug(p_name text)
returns text language plpgsql security definer set search_path = public as $$
declare
  v_base text := left(trim(both '-' from regexp_replace(
    translate(lower(coalesce(p_name, '')), 'áàâäãåéèêëíìîïóòôöõúùûüçñýÿ', 'aaaaaaeeeeiiiiooooouuuucnyy'),
    '[^a-z0-9]+', '-', 'g')), 24);
  v_slug text; v_n int := 1;
begin
  if v_base = '' then v_base := 'team'; end if;
  v_slug := v_base;
  while exists (select 1 from public.challenge_teams where slug = v_slug) loop
    v_n := v_n + 1; v_slug := v_base || '-' || v_n;
  end loop;
  return v_slug;
end $$;
revoke all on function public._challenge_slug(text) from public, anon, authenticated;

-- the owner starts a challenge
create or replace function public.challenge_create(p_name_a text, p_name_b text, p_days integer, p_prize text)
returns json language plpgsql security definer set search_path = public as $$
declare
  v_id bigint; v_a text; v_b text;
  v_na text := left(trim(coalesce(p_name_a, '')), 40);
  v_nb text := left(trim(coalesce(p_name_b, '')), 40);
begin
  if not exists (select 1 from public.profiles where id = auth.uid() and is_admin) then
    raise exception 'Only the owner can do this';
  end if;
  if v_na = '' or v_nb = '' then raise exception 'Fill in both business names'; end if;
  if lower(v_na) = lower(v_nb) then raise exception 'The two businesses need different names'; end if;
  if coalesce(p_days, 0) < 1 or p_days > 60 then raise exception 'A challenge runs 1 to 60 days'; end if;
  insert into public.challenges (name_a, name_b, prize, ends_at)
  values (v_na, v_nb, nullif(left(trim(coalesce(p_prize, '')), 160), ''), now() + make_interval(days => p_days))
  returning id into v_id;
  v_a := public._challenge_slug(v_na);
  insert into public.challenge_teams (slug, challenge_id, side) values (v_a, v_id, 'a');
  v_b := public._challenge_slug(v_nb);
  insert into public.challenge_teams (slug, challenge_id, side) values (v_b, v_id, 'b');
  return json_build_object('id', v_id, 'slug_a', v_a, 'slug_b', v_b);
end $$;
grant execute on function public.challenge_create(text, text, integer, text) to authenticated;

-- the owner takes a challenge down (it disappears from the app)
create or replace function public.challenge_remove(p_id bigint)
returns void language plpgsql security definer set search_path = public as $$
begin
  if not exists (select 1 from public.profiles where id = auth.uid() and is_admin) then
    raise exception 'Only the owner can do this';
  end if;
  update public.challenges set removed = true where id = p_id;
end $$;
grant execute on function public.challenge_remove(bigint) to authenticated;

-- join a side through its link. One side per challenge, no switching. Returns the side you are on.
create or replace function public.challenge_join(p_slug text)
returns json language plpgsql security definer set search_path = public as $$
declare
  v_me uuid := auth.uid(); v_t public.challenge_teams; v_c public.challenges; v_side text;
begin
  if v_me is null then raise exception 'Log in first'; end if;
  select * into v_t from public.challenge_teams where slug = lower(trim(coalesce(p_slug, '')));
  if not found then raise exception 'That challenge link is not valid'; end if;
  select * into v_c from public.challenges where id = v_t.challenge_id;
  if v_c.removed or v_c.ends_at <= now() then raise exception 'That challenge has ended'; end if;
  insert into public.challenge_members (challenge_id, user_id, side) values (v_c.id, v_me, v_t.side)
  on conflict (challenge_id, user_id) do nothing;
  select side into v_side from public.challenge_members where challenge_id = v_c.id and user_id = v_me;
  return json_build_object('id', v_c.id, 'side', v_side, 'switched', v_side <> v_t.side,
                           'name', case when v_side = 'a' then v_c.name_a else v_c.name_b end);
end $$;
grant execute on function public.challenge_join(text) to authenticated;

-- live challenges (and ones that ended in the last 3 days) with their scores, for everyone
create or replace function public.challenge_board()
returns json language sql stable security definer set search_path = public as $$
  select coalesce(json_agg(json_build_object(
    'id', c.id, 'name_a', c.name_a, 'name_b', c.name_b, 'prize', c.prize,
    'starts_at', c.starts_at, 'ends_at', c.ends_at, 'ended', c.ends_at <= now(),
    'slug_a', (select slug from public.challenge_teams t where t.challenge_id = c.id and t.side = 'a'),
    'slug_b', (select slug from public.challenge_teams t where t.challenge_id = c.id and t.side = 'b'),
    'people_a', (select count(*) from public.challenge_members m where m.challenge_id = c.id and m.side = 'a'),
    'people_b', (select count(*) from public.challenge_members m where m.challenge_id = c.id and m.side = 'b'),
    'score_a', s.a, 'score_b', s.b,
    'mine', (select m.side from public.challenge_members m where m.challenge_id = c.id and m.user_id = auth.uid())
  ) order by c.ends_at), '[]'::json)
  from public.challenges c
  cross join lateral (
    select count(*) filter (where x.side = 'a') a, count(*) filter (where x.side = 'b') b
    from (select distinct m.side, b.user_id, b.placed_on
          from public.challenge_members m
          join public.bricks b on b.user_id = m.user_id and not b.gift
                              and b.created_at >= c.starts_at and b.created_at < c.ends_at
          where m.challenge_id = c.id) x
  ) s
  where not c.removed and c.ends_at > now() - interval '3 days';
$$;
grant execute on function public.challenge_board() to anon, authenticated;
