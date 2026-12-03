-- Neon finish (3 Dec 2026): a glowing neon brick, always a separate R19 (not included with the Supporter pass).
-- Six neon colours only: green, yellow, orange, pink, purple, blue. Any other colour becomes neon green.
-- Additive: 'neon' allowed as a finish; place_gift_brick accepts it. use_reward is unchanged, so neon can't be had free.

alter table public.bricks drop constraint if exists bricks_finish_check;
alter table public.bricks add constraint bricks_finish_check check (finish = any (array['plain','gold','glaze','carved','snow','candy','lights','flag','diamond','ruby','emerald','elf','neon']));

create or replace function public.neon_color(p text)
returns text language sql immutable set search_path = public as $$
  select case when upper(coalesce(p, '')) = any (array['#39FF14','#FFF01F','#FF7A00','#FF2BD6','#B026FF','#00B3FF']) then upper(p) else '#39FF14' end;
$$;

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
