-- The first brick of 2027 becomes one of a kind (written 25 Dec 2026). Run after new_year.sql.
--   * new finish 'first2027': the winning brick itself changes on the wall the moment it is placed
--   * only one can ever exist (unique index); nobody can buy it, gift it or win it any other way
--   * once a brick has it, nothing can take it off again (a paid or reward finish would otherwise replace it)
--   * the winner still gets the Sparkler brick and 30 days of Supporter; a reward spent on the winning brick is given back

alter table public.bricks drop constraint if exists bricks_finish_check;
alter table public.bricks add constraint bricks_finish_check check (finish = any (array['plain','gold','glaze','carved','snow','candy','lights','flag','diamond','ruby','emerald','elf','neon','fireworks','confetti','y2027','resolution','sparkler','first2027']));
create unique index if not exists bricks_one_first2027 on public.bricks (finish) where finish = 'first2027';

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
      credit_sparkler = credit_sparkler + 1 + case when new.finish = 'sparkler' then 1 else 0 end,
      credit_glaze = credit_glaze + case when new.finish = 'glaze' then 1 else 0 end,
      credit_gold = credit_gold + case when new.finish = 'gold' then 1 else 0 end,
      credit_carved = credit_carved + case when new.finish = 'carved' then 1 else 0 end,
      credit_diamond = credit_diamond + case when new.finish = 'diamond' then 1 else 0 end,
      credit_ruby = credit_ruby + case when new.finish = 'ruby' then 1 else 0 end,
      credit_emerald = credit_emerald + case when new.finish = 'emerald' then 1 else 0 end,
      credit_elf = credit_elf + case when new.finish = 'elf' then 1 else 0 end,
      supporter_until = greatest(coalesce(supporter_until, now()), now()) + interval '30 days'
    where id = new.user_id;
    if v_year = 2027 then
      update public.bricks set finish = 'first2027' where id = new.id;
    end if;
  end if;
  return new;
end $$;

-- the one-of-a-kind look stays for good
create or replace function public.keep_first_brick() returns trigger
language plpgsql set search_path = public as $$
begin
  new.finish := old.finish;
  return new;
end $$;
drop trigger if exists keep_first_brick on public.bricks;
create trigger keep_first_brick before update on public.bricks for each row
  when (old.finish = 'first2027' and new.finish is distinct from old.finish) execute function public.keep_first_brick();

-- so nobody pays for (or spends a reward on) a finish that can't show: stop it before the payment starts
create or replace function public.first_brick_today(p_user uuid) returns boolean
language sql stable security definer set search_path = public as $$
  select coalesce((select finish = 'first2027' from public.bricks
    where user_id = p_user and placed_on = (now() at time zone 'utc')::date and not gift order by id desc limit 1), false);
$$;
create or replace function public.first_brick_no_extras() returns trigger
language plpgsql security definer set search_path = public as $$
begin
  if public.first_brick_today(new.user_id) then
    raise exception 'Your brick today is the first brick of 2027. It is one of a kind, so its look can''t be changed.';
  end if;
  return new;
end $$;
drop trigger if exists first_brick_no_extras on public.orders;
create trigger first_brick_no_extras before insert on public.orders for each row
  when (new.kind = 'extras' and new.finish <> 'plain') execute function public.first_brick_no_extras();

do $$
declare d text := pg_get_functiondef('public.use_reward(text,text,text)'::regprocedure);
  a text := 'if v_user is null then raise exception ''Please log in first''; end if;';
begin
  if position('first_brick_today' in d) > 0 then return; end if;
  if position(a in d) = 0 then raise exception 'use_reward patch did not match'; end if;
  execute replace(d, a, a || '
  if public.first_brick_today(v_user) then
    raise exception ''Your brick today is the first brick of 2027. It is one of a kind, so its look can''''t be changed.'';
  end if;');
end $$;

revoke all on function public.first_brick_today(uuid) from public, anon, authenticated;
revoke all on function public.keep_first_brick() from public, anon, authenticated;
revoke all on function public.first_brick_no_extras() from public, anon, authenticated;
