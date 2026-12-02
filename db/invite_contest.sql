-- Growth tools (2 Dec 2026)
-- 1. Cleaner "Where people come from": fb/ig/tt/wa/yt merged with facebook/instagram/tiktok/whatsapp/youtube,
--    visits split into new visitors and returning builders, and friend-link sign-ups counted as invites.
-- 2. Weekly top inviter: whoever brings the most friends who place their first brick in a week (Monday to Sunday,
--    South African time) wins a free Gold brick and a month of Supporter (the same prize as a milestone brick).
--    The week is settled the first time anyone loads the board after it ends.
-- Additive: one new column, one new table, new functions; log_visit / set_source / owner_sources replaced.

create or replace function public.norm_src(p text)
returns text language sql immutable set search_path = public as $$
  select case s when 'fb' then 'facebook' when 'ig' then 'instagram' when 'tt' then 'tiktok'
                when 'wa' then 'whatsapp' when 'yt' then 'youtube' when 'ref' then 'invite' else s end
  from (select coalesce(nullif(lower(regexp_replace(left(coalesce(p, ''), 24), '[^a-zA-Z0-9_-]', '', 'g')), ''), 'direct') as s) x;
$$;

alter table public.visits add column if not exists is_return boolean;   -- null = logged before 2 Dec 2026 (not split)
update public.visits set src = public.norm_src(src) where src <> public.norm_src(src);
update public.profiles set source = public.norm_src(source) where source is not null and source <> public.norm_src(source);

drop function if exists public.log_visit(text);
create or replace function public.log_visit(p_src text, p_returning boolean default null)
returns void language sql security definer set search_path = public as $$
  insert into public.visits (src, is_return) values (public.norm_src(p_src), p_returning);
$$;
grant execute on function public.log_visit(text, boolean) to anon, authenticated;

create or replace function public.set_source(p_src text)
returns void language sql security definer set search_path = public as $$
  update public.profiles set source = public.norm_src(p_src)
  where id = auth.uid() and source is null and created_at > now() - interval '1 day';
$$;

create or replace function public.owner_sources()
returns jsonb language plpgsql stable security definer set search_path = public as $$
begin
  if not exists (select 1 from public.profiles where id = auth.uid() and is_admin) then
    raise exception 'Only the owner can see this';
  end if;
  return coalesce((
    select jsonb_agg(jsonb_build_object('src', s, 'new', n, 'returning', r, 'older', o, 'signups', u)
                     order by u desc, n desc, (n + r + o) desc)
    from (
      select s, sum(n)::int n, sum(r)::int r, sum(o)::int o, sum(u)::int u from (
        select src s, count(*) filter (where is_return is false) n, count(*) filter (where is_return) r,
               count(*) filter (where is_return is null) o, 0 u
        from public.visits where created_at > now() - interval '30 days' group by 1
        union all
        select case when referred_by is not null then 'invite'
                    when source is not null then source
                    when created_at < '2026-11-27' then 'before tracking'
                    else 'unknown' end, 0, 0, 0, count(*)
        from public.profiles where created_at > now() - interval '30 days' group by 1
      ) x group by s
    ) y), '[]'::jsonb);
end $$;

-- ---------------- weekly top inviter ----------------
create table if not exists public.invite_winners (
  week date primary key,                    -- the Monday the week started
  user_id uuid references public.profiles(id) on delete set null,   -- null: nobody qualified that week
  friends integer not null default 0,
  settled_at timestamptz not null default now(),
  seen boolean not null default false
);
alter table public.invite_winners enable row level security;
revoke all on public.invite_winners from anon, authenticated;

-- inviters ranked by friends whose first brick went up in the week starting p_week (South African dates)
create or replace function public._invite_rank(p_week date)
returns table (user_id uuid, friends int, reached bigint)
language sql stable security definer set search_path = public as $$
  select p.referred_by, count(*)::int, max(f.first_id)
  from public.profiles p
  join (select b.user_id, min(b.id) first_id, min((b.created_at at time zone 'Africa/Johannesburg')::date) first_day
        from public.bricks b where not b.gift group by b.user_id) f on f.user_id = p.id
  join public.profiles r on r.id = p.referred_by
  where p.referred_by is not null and f.first_day between p_week and p_week + 6
  group by p.referred_by
  order by count(*) desc, max(f.first_id) asc;   -- a tie goes to whoever got there first
$$;
revoke all on function public._invite_rank(date) from public, anon, authenticated;

create or replace function public.invite_board()
returns json language plpgsql security definer set search_path = public as $$
declare
  v_me uuid := auth.uid();
  v_today date := (now() at time zone 'Africa/Johannesburg')::date;
  v_week date := v_today - (extract(isodow from v_today)::int - 1);
  v_prev date := v_week - 7;
  v_win record;
  v_done boolean;
begin
  -- settle last week once (the contest started with the week of 30 Nov 2026)
  if v_prev >= date '2026-11-30' and not exists (select 1 from public.invite_winners where week = v_prev) then
    select * into v_win from public._invite_rank(v_prev) limit 1;
    insert into public.invite_winners (week, user_id, friends)
    values (v_prev, v_win.user_id, coalesce(v_win.friends, 0))
    on conflict (week) do nothing
    returning true into v_done;
    if v_done and v_win.user_id is not null then
      update public.profiles set
        credit_gold = credit_gold + 1,
        supporter_until = greatest(coalesce(supporter_until, now()), now()) + interval '30 days'
      where id = v_win.user_id;
    end if;
  end if;

  return json_build_object(
    'week', v_week,
    'ends', v_week + 6,
    'top', coalesce((select json_agg(json_build_object('name', coalesce(p.display_name, 'A builder'), 'country', p.country,
                                                         'friends', t.friends, 'me', t.user_id = v_me) order by t.rn)
                     from (select k.*, row_number() over () rn from public._invite_rank(v_week) k limit 5) t
                     join public.profiles p on p.id = t.user_id), '[]'::json),
    'mine', coalesce((select k.friends from public._invite_rank(v_week) k where k.user_id = v_me), 0),
    'last', (select json_build_object('name', coalesce(p.display_name, 'A builder'), 'country', p.country,
                                      'friends', w.friends, 'me', w.user_id = v_me)
             from public.invite_winners w join public.profiles p on p.id = w.user_id
             where w.week = v_prev),
    'won', (select json_build_object('week', w.week, 'friends', w.friends)
            from public.invite_winners w where w.user_id = v_me and v_me is not null and not w.seen
            order by w.week desc limit 1));
end $$;
grant execute on function public.invite_board() to anon, authenticated;

create or replace function public.invite_win_seen()
returns void language sql security definer set search_path = public as $$
  update public.invite_winners set seen = true where user_id = auth.uid() and not seen;
$$;
grant execute on function public.invite_win_seen() to authenticated;
