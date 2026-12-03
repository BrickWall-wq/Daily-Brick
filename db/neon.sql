-- Neon finish (3 Dec 2026): a glowing neon brick, R19 like the other finishes (included with the Supporter pass).
-- Six neon colours only: green, yellow, orange, pink, purple, blue. Any other colour becomes neon green.
-- Additive: 'neon' allowed as a finish; use_reward and place_gift_brick accept it.

alter table public.bricks drop constraint if exists bricks_finish_check;
alter table public.bricks add constraint bricks_finish_check check (finish = any (array['plain','gold','glaze','carved','snow','candy','lights','flag','diamond','ruby','emerald','elf','neon']));

create or replace function public.neon_color(p text)
returns text language sql immutable set search_path = public as $$
  select case when upper(coalesce(p, '')) = any (array['#39FF14','#FFF01F','#FF7A00','#FF2BD6','#B026FF','#00B3FF']) then upper(p) else '#39FF14' end;
$$;

create or replace function public.use_reward(p_color text, p_finish text, p_message text default null::text)
 returns bricks language plpgsql security definer set search_path to 'public'
as $function$
declare
  v_user uuid := auth.uid();
  v_profile public.profiles;
  v_today date := (now() at time zone 'utc')::date;
  v_has int;
  v_supporter boolean;
  v_gem boolean := p_finish in ('diamond', 'ruby', 'emerald', 'elf');
  v_festive boolean := p_finish in ('snow', 'candy', 'lights');
  v_msg text := nullif(left(btrim(regexp_replace(coalesce(p_message, ''), '\s+', ' ', 'g')), 12), '');
  v_brick public.bricks;
begin
  if v_user is null then raise exception 'Please log in first'; end if;
  if p_finish not in ('glaze', 'gold', 'carved', 'snow', 'candy', 'lights', 'flag', 'neon', 'diamond', 'ruby', 'emerald', 'elf') then
    raise exception 'Choose a finish first';
  end if;
  if p_finish = 'neon' then p_color := public.neon_color(p_color); end if;
  if v_festive and not public.festive_season() then
    raise exception 'Christmas finishes are only available from 15 November to 6 January';
  end if;
  if not public.message_allowed(v_msg) then
    raise exception 'That writing isn''t allowed on the wall. Please try something else.';
  end if;
  select * into v_profile from public.profiles where id = v_user for update;
  if p_finish = 'flag' and v_profile.country is null then
    raise exception 'Choose your country on the Me tab first';
  end if;
  v_supporter := coalesce(v_profile.supporter_until > now(), false);
  v_has := case p_finish when 'glaze' then v_profile.credit_glaze
                         when 'gold' then v_profile.credit_gold
                         when 'carved' then v_profile.credit_carved
                         when 'diamond' then v_profile.credit_diamond
                         when 'ruby' then v_profile.credit_ruby
                         when 'emerald' then v_profile.credit_emerald
                         when 'elf' then v_profile.credit_elf
                         else 0 end;
  if p_finish = 'diamond' and v_has < 1 then raise exception 'The Diamond brick is legendary. Earn one with a 50-day streak.'; end if;
  if p_finish = 'ruby' and v_has < 1 then raise exception 'The Ruby brick is rare. Earn one with a 14-day streak.'; end if;
  if p_finish = 'emerald' and v_has < 1 then raise exception 'The Emerald brick is rare. Earn one by bringing 5 friends to Daily Brick.'; end if;
  if p_finish = 'elf' and v_has < 1 then raise exception 'The Elf brick is legendary. Win one by catching the Wall Elf.'; end if;
  if not v_supporter and v_has < 1 then raise exception 'You do not have that reward yet'; end if;

  if exists (select 1 from public.bricks where user_id = v_user and placed_on = v_today) then
    v_brick := public.apply_paid_extras(v_user, p_color, p_finish, v_msg);
  else
    v_brick := public._place_brick(v_user, p_color, p_finish, v_msg, true);
  end if;

  if v_gem then
    update public.profiles set
      credit_diamond = credit_diamond - case when p_finish = 'diamond' then 1 else 0 end,
      credit_ruby = credit_ruby - case when p_finish = 'ruby' then 1 else 0 end,
      credit_emerald = credit_emerald - case when p_finish = 'emerald' then 1 else 0 end,
      credit_elf = credit_elf - case when p_finish = 'elf' then 1 else 0 end
    where id = v_user;
  elsif not v_supporter then
    update public.profiles set
      credit_glaze = credit_glaze - case when p_finish = 'glaze' then 1 else 0 end,
      credit_gold = credit_gold - case when p_finish = 'gold' then 1 else 0 end,
      credit_carved = credit_carved - case when p_finish = 'carved' then 1 else 0 end
    where id = v_user;
  end if;
  return v_brick;
end;
$function$;

create or replace function public.place_gift_brick(p_user uuid, p_color text, p_finish text, p_to text, p_note text)
 returns bricks language plpgsql security definer set search_path to 'public'
as $function$
declare
  v_today date := (now() at time zone 'utc')::date;
  v_to text := left(btrim(regexp_replace(coalesce(p_to, ''), '\s+', ' ', 'g')), 12);
  v_note text := nullif(left(btrim(regexp_replace(coalesce(p_note, ''), '\s+', ' ', 'g')), 100), '');
  v_finish text := coalesce(p_finish, 'plain');
  v_brick public.bricks;
  v_code text;
begin
  if v_to = '' then
    raise exception 'Write the name of the person the brick is for';
  end if;
  if not public.message_allowed(v_to) or not public.message_allowed(v_note) then
    raise exception 'That writing isn''t allowed on the wall. Please try something else.';
  end if;
  if v_finish not in ('plain', 'gold', 'glaze', 'carved', 'snow', 'candy', 'lights', 'flag', 'neon') then
    v_finish := 'plain';
  end if;
  if v_finish = 'neon' then p_color := public.neon_color(p_color); end if;
  insert into public.bricks (user_id, placed_on, color, finish, message, is_premium, biz, gift)
  values (p_user, v_today, coalesce(p_color, '#C9A27E'), v_finish, v_to, true, false, true)
  returning * into v_brick;
  update public.wall_stats set total_bricks = total_bricks + 1 where id = 1;
  loop
    v_code := upper(substr(md5(random()::text || clock_timestamp()::text), 1, 8));
    exit when not exists (select 1 from public.gifts where code = v_code);
  end loop;
  insert into public.gifts (code, brick_id, from_user, to_name, note) values (v_code, v_brick.id, p_user, v_to, v_note);
  return v_brick;
end;
$function$;
