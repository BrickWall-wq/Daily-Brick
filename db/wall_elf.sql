-- The Wall Elf: one elf hides behind a brick each day (South African date); the first builder to tap him wins a legendary Elf brick.
-- Additive: a new credit column, the 'elf' finish allowed, a new table and two new functions, and use_reward taught about the Elf brick.
alter table public.profiles add column if not exists credit_elf integer not null default 0;

alter table public.bricks drop constraint if exists bricks_finish_check;
alter table public.bricks add constraint bricks_finish_check check (finish = any (array['plain','gold','glaze','carved','snow','candy','lights','flag','diamond','ruby','emerald','elf']));

create table if not exists public.elf_hunt (
  day date primary key,
  brick_id bigint not null,
  caught_by uuid references public.profiles(id) on delete set null,
  caught_at timestamptz
);
alter table public.elf_hunt enable row level security;
revoke all on public.elf_hunt from anon, authenticated;

-- today's hunt: where the elf hides, or who caught him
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
    delete from public.elf_hunt where day = v_day;   -- his brick is gone: hide somewhere else
    v := null;
  end if;
  if v.day is null then
    select max(id) into v_max from public.bricks;
    if v_max is null then return json_build_object('state', 'off'); end if;
    -- somewhere among the newest 900 bricks, so he is always on the flat wall (it shows the newest 1,000)
    select id into v_pick from public.bricks where id > v_max - 900 order by random() limit 1;
    insert into public.elf_hunt (day, brick_id) values (v_day, v_pick) on conflict (day) do nothing;
    select * into v from public.elf_hunt where day = v_day;
  end if;
  if v.caught_by is not null then
    select display_name into v_name from public.profiles where id = v.caught_by;
    return json_build_object('state', 'caught', 'name', coalesce(v_name, 'A builder'), 'at', v.caught_at, 'mine', v.caught_by = auth.uid());
  end if;
  return json_build_object('state', 'hiding', 'brick', v.brick_id);
end $$;

-- tap the elf: the first builder each day wins (one win per builder per 7 days); the owner can test without winning
create or replace function public.catch_elf(p_brick bigint)
returns json language plpgsql security definer set search_path = public as $$
declare
  v_user uuid := auth.uid();
  v_day date := (now() at time zone 'Africa/Johannesburg')::date;
  v public.elf_hunt;
  v_last date;
begin
  if v_user is null then raise exception 'Log in to catch the elf'; end if;
  select * into v from public.elf_hunt where day = v_day for update;
  if not found then raise exception 'The elf isn''t hiding right now. Try again in a moment.'; end if;
  if v.caught_by is not null then
    if v.caught_by = v_user then return json_build_object('ok', true, 'again', true); end if;
    raise exception 'Too slow! Someone already caught the elf today. He hides again at midnight.';
  end if;
  if p_brick is distinct from v.brick_id then raise exception 'The elf isn''t there. Keep looking!'; end if;
  if exists (select 1 from public.profiles where id = v_user and is_admin) then
    return json_build_object('ok', true, 'test', true);
  end if;
  select max(day) into v_last from public.elf_hunt where caught_by = v_user and day > v_day - 7;
  if v_last is not null then
    raise exception 'You already caught the elf this week, so he''s letting someone else have a turn. You can catch him again from %.', to_char(v_last + 7, 'FMDD FMMonth');
  end if;
  update public.elf_hunt set caught_by = v_user, caught_at = now() where day = v_day;
  update public.profiles set credit_elf = credit_elf + 1 where id = v_user;
  return json_build_object('ok', true);
end $$;

revoke all on function public.elf_today() from public;
revoke all on function public.catch_elf(bigint) from public;
grant execute on function public.elf_today() to anon, authenticated;
grant execute on function public.catch_elf(bigint) to authenticated;
revoke execute on function public.catch_elf(bigint) from anon;   -- Supabase gives new functions to guests by default

-- let the Elf brick be placed with use_reward (the same way as the other legendary bricks)
do $$
declare d text := pg_get_functiondef('public.use_reward(text,text,text)'::regprocedure);
  pairs text[][] := array[
    array['p_finish in (''diamond'', ''ruby'', ''emerald'');', 'p_finish in (''diamond'', ''ruby'', ''emerald'', ''elf'');'],
    array['''flag'', ''diamond'', ''ruby'', ''emerald'')', '''flag'', ''diamond'', ''ruby'', ''emerald'', ''elf'')'],
    array['when ''emerald'' then v_profile.credit_emerald', 'when ''emerald'' then v_profile.credit_emerald
                         when ''elf'' then v_profile.credit_elf'],
    array['Earn one by bringing 5 friends to Daily Brick.''; end if;', 'Earn one by bringing 5 friends to Daily Brick.''; end if;
  if p_finish = ''elf'' and v_has < 1 then raise exception ''The Elf brick is legendary. Win one by catching the Wall Elf.''; end if;'],
    array['credit_emerald = credit_emerald - case when p_finish = ''emerald'' then 1 else 0 end', 'credit_emerald = credit_emerald - case when p_finish = ''emerald'' then 1 else 0 end,
      credit_elf = credit_elf - case when p_finish = ''elf'' then 1 else 0 end']];
  i int;
begin
  for i in 1 .. array_length(pairs, 1) loop
    if position(pairs[i][1] in d) = 0 then raise exception 'use_reward patch % did not match', i; end if;
    d := replace(d, pairs[i][1], pairs[i][2]);
  end loop;
  execute d;
end $$;
