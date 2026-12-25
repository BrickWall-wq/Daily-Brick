-- New Year 2027 (written 25 Dec 2026). Everything here is additive: new columns, tables and functions,
-- three more finishes allowed, and small patches to use_reward, place_gift_brick, elf_today and catch_elf.
--   * New Year finishes (R19, included with Supporter), on sale 29 Dec to 6 Jan: fireworks, confetti, y2027 (gold "2027" stamp)
--   * Resolution brick: a free finish from 26 Dec to 7 Jan, placed with place_resolution_brick()
--   * Sparkler brick: a new legendary brick, won by placing the first brick of the year or by catching the party popper
--   * First brick of the year: the first brick placed on 1 January (South African time) wins a Sparkler brick + 30 days of Supporter
--   * January Challenge: place a brick every day of January (freezes count); the brick on 31 January wins a Gold brick + 30 days of Supporter
--   * From 1 January 2027 the Wall Elf goes home and a party popper hides instead (same game, it wins a Sparkler brick)

alter table public.profiles add column if not exists credit_sparkler integer not null default 0;

alter table public.bricks drop constraint if exists bricks_finish_check;
alter table public.bricks add constraint bricks_finish_check check (finish = any (array['plain','gold','glaze','carved','snow','candy','lights','flag','diamond','ruby','emerald','elf','neon','fireworks','confetti','y2027','resolution','sparkler']));

-- seasons (South African dates)
create or replace function public.newyear_season() returns boolean language sql stable as $$
  select (extract(month from d) = 12 and extract(day from d) >= 29) or (extract(month from d) = 1 and extract(day from d) <= 6)
  from (select (now() at time zone 'Africa/Johannesburg')::date as d) x;
$$;
create or replace function public.resolution_season() returns boolean language sql stable as $$
  select (extract(month from d) = 12 and extract(day from d) >= 26) or (extract(month from d) = 1 and extract(day from d) <= 7)
  from (select (now() at time zone 'Africa/Johannesburg')::date as d) x;
$$;

-- the free Resolution brick (today's daily brick, with the Resolution design)
create or replace function public.place_resolution_brick(p_color text default null, p_message text default null)
returns public.bricks language plpgsql security definer set search_path = public as $$
begin
  if not public.resolution_season() then
    raise exception 'Resolution bricks are only available from 26 December to 7 January';
  end if;
  return public._place_brick(auth.uid(), p_color, 'resolution',
    nullif(left(btrim(regexp_replace(coalesce(p_message, ''), '\s+', ' ', 'g')), 12), ''), false);
end $$;

-- use_reward: Supporters get the New Year finishes free; the Sparkler brick is placed like the other legendary bricks
do $$
declare d text := pg_get_functiondef('public.use_reward(text,text,text)'::regprocedure);
  pairs text[][] := array[
    array['v_gem boolean := p_finish in (''diamond'', ''ruby'', ''emerald'', ''elf'');',
          'v_gem boolean := p_finish in (''diamond'', ''ruby'', ''emerald'', ''elf'', ''sparkler'');'],
    array['''flag'', ''diamond'', ''ruby'', ''emerald'', ''elf'') then',
          '''flag'', ''diamond'', ''ruby'', ''emerald'', ''elf'', ''fireworks'', ''confetti'', ''y2027'', ''sparkler'') then'],
    array['raise exception ''Christmas finishes are only available from 15 November to 6 January'';
  end if;',
          'raise exception ''Christmas finishes are only available from 15 November to 6 January'';
  end if;
  if p_finish in (''fireworks'', ''confetti'', ''y2027'') and not public.newyear_season() then
    raise exception ''New Year finishes are only available from 29 December to 6 January'';
  end if;'],
    array['when ''elf'' then v_profile.credit_elf',
          'when ''elf'' then v_profile.credit_elf
                         when ''sparkler'' then v_profile.credit_sparkler'],
    array['Win one by catching the Wall Elf.''; end if;',
          'Win one by catching the Wall Elf.''; end if;
  if p_finish = ''sparkler'' and v_has < 1 then raise exception ''The Sparkler brick is legendary. Win one by placing the first brick of the year or catching the party popper.''; end if;'],
    array['credit_elf = credit_elf - case when p_finish = ''elf'' then 1 else 0 end',
          'credit_elf = credit_elf - case when p_finish = ''elf'' then 1 else 0 end,
      credit_sparkler = credit_sparkler - case when p_finish = ''sparkler'' then 1 else 0 end']];
  i int;
begin
  for i in 1 .. array_length(pairs, 1) loop
    if position(pairs[i][1] in d) = 0 then raise exception 'use_reward patch % did not match', i; end if;
    d := replace(d, pairs[i][1], pairs[i][2]);
  end loop;
  execute d;
end $$;

-- gift bricks can have the New Year finishes too (the payment server checks the season)
do $$
declare d text := pg_get_functiondef('public.place_gift_brick(uuid,text,text,text,text)'::regprocedure);
  a text := '''lights'', ''flag'', ''neon'') then';
begin
  if position(a in d) = 0 then raise exception 'place_gift_brick patch did not match'; end if;
  execute replace(d, a, '''lights'', ''flag'', ''neon'', ''fireworks'', ''confetti'', ''y2027'') then');
end $$;

-- ---------- first brick of the year ----------
create table if not exists public.new_year_first (
  year int primary key,
  brick_id bigint not null,
  user_id uuid references public.profiles(id) on delete set null,
  placed_at timestamptz not null default now()
);
alter table public.new_year_first enable row level security;
revoke all on public.new_year_first from anon, authenticated;

create or replace function public.new_year_first_brick() returns trigger
language plpgsql security definer set search_path = public as $$
declare
  v_local timestamp := now() at time zone 'Africa/Johannesburg';
  v_year int := extract(year from v_local)::int;
begin
  if new.gift or v_local::date <> make_date(v_year, 1, 1) then return new; end if;
  if exists (select 1 from public.profiles where id = new.user_id and is_admin) then return new; end if;   -- the owner can't win
  insert into public.new_year_first (year, brick_id, user_id) values (v_year, new.id, new.user_id) on conflict (year) do nothing;
  if found then
    update public.profiles set
      credit_sparkler = credit_sparkler + 1,
      supporter_until = greatest(coalesce(supporter_until, now()), now()) + interval '30 days'
    where id = new.user_id;
  end if;
  return new;
end $$;
drop trigger if exists new_year_first_brick on public.bricks;
create trigger new_year_first_brick after insert on public.bricks for each row execute function public.new_year_first_brick();

-- who placed the first brick of the coming (or current) year, if anyone yet
create or replace function public.new_year_board() returns json
language plpgsql stable security definer set search_path = public as $$
declare
  v_local timestamp := now() at time zone 'Africa/Johannesburg';
  v_year int := extract(year from v_local)::int + case when extract(month from v_local) = 12 then 1 else 0 end;
  v record;
begin
  select f.placed_at, f.brick_id, f.user_id, coalesce(p.display_name, 'A builder') as name, p.country
    into v from public.new_year_first f left join public.profiles p on p.id = f.user_id where f.year = v_year;
  if not found then return json_build_object('year', v_year, 'first', null); end if;
  return json_build_object('year', v_year, 'first', json_build_object('name', v.name, 'country', v.country,
    'at', v.placed_at, 'brick', v.brick_id, 'mine', v.user_id = auth.uid()));
end $$;

-- ---------- January Challenge ----------
create table if not exists public.year_challenge (
  year int not null,
  user_id uuid not null references public.profiles(id) on delete cascade,
  joined_on date not null,
  out_on date,
  rewarded boolean not null default false,
  primary key (year, user_id)
);
alter table public.year_challenge enable row level security;
revoke all on public.year_challenge from anon, authenticated;

-- runs whenever a builder's daily brick moves last_brick_date on (the brick day, as the app counts it)
create or replace function public.year_challenge_track() returns trigger
language plpgsql security definer set search_path = public as $$
declare
  v_d date := new.last_brick_date;
  v_y int;
begin
  if v_d is null or v_d is not distinct from old.last_brick_date then return new; end if;
  v_y := extract(year from v_d)::int;
  if v_y < 2027 or extract(month from v_d) <> 1 then return new; end if;
  if v_d = make_date(v_y, 1, 1) then
    insert into public.year_challenge (year, user_id, joined_on) values (v_y, new.id, v_d) on conflict do nothing;
    return new;
  end if;
  if new.current_streak <= 1 then
    -- the streak started again: a missed day that freezes couldn't cover
    update public.year_challenge set out_on = v_d where year = v_y and user_id = new.id and out_on is null;
  elsif v_d = make_date(v_y, 1, 31) then
    update public.year_challenge set rewarded = true where year = v_y and user_id = new.id and out_on is null and not rewarded;
    if found then
      new.credit_gold := new.credit_gold + 1;
      new.supporter_until := greatest(coalesce(new.supporter_until, now()), now()) + interval '30 days';
    end if;
  end if;
  return new;
end $$;
drop trigger if exists year_challenge_track on public.profiles;
create trigger year_challenge_track before update of last_brick_date on public.profiles
  for each row execute function public.year_challenge_track();

create or replace function public.year_challenge_board() returns json
language plpgsql stable security definer set search_path = public as $$
declare
  v_today date := (now() at time zone 'utc')::date;   -- brick days, as the app counts them
  v_year int := extract(year from v_today)::int + case when extract(month from v_today) = 12 then 1 else 0 end;
  v_joined int; v_in int; v_done int;
  m public.year_challenge; p public.profiles;
begin
  select count(*),
         count(*) filter (where c.out_on is null and (c.rewarded or pr.last_brick_date >= v_today - 1 - least(coalesce(pr.freezes, 0), 3))),
         count(*) filter (where c.rewarded)
    into v_joined, v_in, v_done
    from public.year_challenge c join public.profiles pr on pr.id = c.user_id where c.year = v_year;
  if auth.uid() is not null then
    select * into m from public.year_challenge where year = v_year and user_id = auth.uid();
    select * into p from public.profiles where id = auth.uid();
  end if;
  return json_build_object('year', v_year, 'today', v_today, 'joined', v_joined, 'still_in', v_in, 'finished', v_done,
    'me', case when m.user_id is null then null else json_build_object('out', m.out_on is not null or
              (not m.rewarded and p.last_brick_date < v_today - 1 - least(coalesce(p.freezes, 0), 3)), 'rewarded', m.rewarded) end);
end $$;

-- ---------- the hider: the Wall Elf until 31 Dec 2026, a party popper from 1 Jan 2027 ----------
create or replace function public.hider_kind(p_day date) returns text language sql immutable as $$
  select case when p_day >= date '2027-01-01' then 'popper' else 'elf' end;
$$;

create or replace function public.elf_today()
returns json language plpgsql security definer set search_path = public as $$
declare
  v_day date := (now() at time zone 'Africa/Johannesburg')::date;
  v public.elf_hunt;
  v_max bigint;
  v_pick bigint;
  v_name text;
begin
  select * into v from public.elf_hunt where day = v_day;
  if found and v.caught_by is null and not exists (select 1 from public.bricks where id = v.brick_id) then
    delete from public.elf_hunt where day = v_day;   -- the brick is gone: hide somewhere else
    v := null;
  end if;
  if v.day is null then
    select max(id) into v_max from public.bricks;
    if v_max is null then return json_build_object('state', 'off'); end if;
    -- somewhere among the newest 900 bricks, so it is always on the flat wall (it shows the newest 1,000)
    select id into v_pick from public.bricks where id > v_max - 900 order by random() limit 1;
    insert into public.elf_hunt (day, brick_id) values (v_day, v_pick) on conflict (day) do nothing;
    select * into v from public.elf_hunt where day = v_day;
  end if;
  if v.caught_by is not null then
    select display_name into v_name from public.profiles where id = v.caught_by;
    return json_build_object('state', 'caught', 'kind', public.hider_kind(v_day), 'name', coalesce(v_name, 'A builder'), 'at', v.caught_at, 'mine', v.caught_by = auth.uid());
  end if;
  return json_build_object('state', 'hiding', 'kind', public.hider_kind(v_day), 'brick', v.brick_id);
end $$;

create or replace function public.catch_elf(p_brick bigint)
returns json language plpgsql security definer set search_path = public as $$
declare
  v_user uuid := auth.uid();
  v_day date := (now() at time zone 'Africa/Johannesburg')::date;
  v_kind text := public.hider_kind(v_day);
  v_who text := case when public.hider_kind(v_day) = 'popper' then 'the party popper' else 'the elf' end;
  v_who_cap text := case when public.hider_kind(v_day) = 'popper' then 'The party popper' else 'The elf' end;
  v public.elf_hunt;
  v_last date;
begin
  if v_user is null then raise exception 'Log in to catch %', v_who; end if;
  select * into v from public.elf_hunt where day = v_day for update;
  if not found then raise exception '% isn''t hiding right now. Try again in a moment.', v_who_cap; end if;
  if v.caught_by is not null then
    if v.caught_by = v_user then return json_build_object('ok', true, 'again', true, 'kind', v_kind); end if;
    raise exception 'Too slow! Someone already caught % today. It hides again at midnight.', v_who;
  end if;
  if p_brick is distinct from v.brick_id then raise exception '% isn''t there. Keep looking!', v_who_cap; end if;
  if exists (select 1 from public.profiles where id = v_user and is_admin) then
    return json_build_object('ok', true, 'test', true, 'kind', v_kind);
  end if;
  select max(day) into v_last from public.elf_hunt where caught_by = v_user and day > v_day - 7;
  if v_last is not null then
    raise exception 'You already won this week, so % is letting someone else have a turn. You can catch it again from %.', v_who, to_char(v_last + 7, 'FMDD FMMonth');
  end if;
  update public.elf_hunt set caught_by = v_user, caught_at = now() where day = v_day;
  if v_kind = 'popper' then
    update public.profiles set credit_sparkler = credit_sparkler + 1 where id = v_user;
  else
    update public.profiles set credit_elf = credit_elf + 1 where id = v_user;
  end if;
  return json_build_object('ok', true, 'kind', v_kind);
end $$;

-- who may call what (Supabase gives new functions to guests by default)
revoke all on function public.place_resolution_brick(text, text) from public, anon;
grant execute on function public.place_resolution_brick(text, text) to authenticated;
revoke all on function public.new_year_board() from public;
grant execute on function public.new_year_board() to anon, authenticated;
revoke all on function public.year_challenge_board() from public;
grant execute on function public.year_challenge_board() to anon, authenticated;
revoke all on function public.elf_today() from public;
grant execute on function public.elf_today() to anon, authenticated;
revoke all on function public.catch_elf(bigint) from public, anon;
grant execute on function public.catch_elf(bigint) to authenticated;
revoke all on function public.new_year_first_brick() from public, anon, authenticated;
revoke all on function public.year_challenge_track() from public, anon, authenticated;
