-- Billboards on the 2D wall (3 Dec 2026)
-- A business rents one giant brick (3 bricks wide, 3 rows high) for 7 days. It is set into the wall just above the
-- newest bricks when it is bought, so builders' bricks flow around it and it slowly sinks as the wall grows.
-- It takes whole brick spaces only (3 + 4 + 3); the two half spaces in its middle row are its own half bricks,
-- so no builder's brick is ever cut. The app works out the exact spaces from anchor_brick (the newest brick when
-- it went up). The 3D wall is not changed.
-- Additive: a new table, 3 new functions, 'billboard' allowed as an order kind, fulfill_order taught about it.

create table if not exists public.billboards (
  id bigserial primary key,
  user_id uuid not null references public.profiles(id) on delete cascade,
  order_ref text unique,
  anchor_brick bigint not null default 0,
  line text,
  starts_at timestamptz not null default now(),
  until timestamptz not null,
  removed boolean not null default false
);
alter table public.billboards enable row level security;
revoke all on public.billboards from anon, authenticated;

alter table public.orders drop constraint if exists orders_kind_check;
alter table public.orders add constraint orders_kind_check
  check (kind = any (array['extras','business','freeze','supporter','gift','tower','billboard']));

-- billboards on the wall now, oldest first, with the business details people may see
create or replace function public.billboards_active()
returns json language sql stable security definer set search_path = public as $$
  select coalesce(json_agg(json_build_object(
    'id', b.id, 'user_id', b.user_id, 'anchor', b.anchor_brick, 'line', b.line, 'until', b.until,
    'name', coalesce(nullif(p.business_name, ''), p.display_name, 'A business'),
    'logo_url', case when p.logo_status = 'approved' then p.logo_url end,
    'website', case when p.website_status = 'approved' then p.website end) order by b.anchor_brick, b.id), '[]'::json)
  from public.billboards b join public.profiles p on p.id = b.user_id
  where not b.removed and b.until > now();
$$;
grant execute on function public.billboards_active() to anon, authenticated;

-- how many billboards are up right now, and when the next space frees up (at most 2 at a time)
create or replace function public.billboard_space()
returns json language sql stable security definer set search_path = public as $$
  select json_build_object('used', count(*), 'max', 2, 'next_free', min(until))
  from public.billboards where not removed and until > now();
$$;
grant execute on function public.billboard_space() to anon, authenticated;

-- the owner can take a billboard down early
create or replace function public.billboard_remove(p_id bigint)
returns void language plpgsql security definer set search_path = public as $$
begin
  if not exists (select 1 from public.profiles where id = auth.uid() and is_admin) then
    raise exception 'Only the owner can do this';
  end if;
  update public.billboards set removed = true where id = p_id;
end $$;
grant execute on function public.billboard_remove(bigint) to authenticated;

create or replace function public.fulfill_order(p_reference text, p_amount integer, p_currency text)
 returns orders language plpgsql security definer set search_path to 'public'
as $function$
declare
  v_order public.orders;
  v_brick public.bricks;
  v_t public.tower_sponsors;
  v_no int;
begin
  select * into v_order from public.orders where reference = p_reference for update;
  if not found then raise exception 'Order not found'; end if;
  if v_order.status = 'paid' then return v_order; end if;
  if p_amount < v_order.amount or upper(p_currency) <> upper(v_order.currency) then
    update public.orders set status = 'failed' where id = v_order.id returning * into v_order;
    return v_order;
  end if;

  if v_order.kind = 'tower' then
    v_no := v_order.tower_no;
    perform pg_advisory_xact_lock(424242);
    select * into v_t from public.tower_sponsors where tower_no = v_no;
    if found and v_t.user_id <> v_order.user_id and v_t.until > now() then
      -- someone else got this tower first: give the nearest free one (an upcoming tower if all are taken)
      select g into v_no from generate_series(1, greatest(public.towers_built(), 1) + 50) g
      where not exists (select 1 from public.tower_sponsors s where s.tower_no = g and s.until > now() and s.user_id <> v_order.user_id)
      order by abs(g - v_order.tower_no), g limit 1;
      select * into v_t from public.tower_sponsors where tower_no = v_no;
    end if;
    insert into public.tower_sponsors (tower_no, user_id, until, started_at)
    values (v_no, v_order.user_id, now() + interval '30 days', now())
    on conflict (tower_no) do update set
      until = case when tower_sponsors.user_id = excluded.user_id and tower_sponsors.until > now()
                   then tower_sponsors.until + interval '30 days' else excluded.until end,
      started_at = case when tower_sponsors.user_id = excluded.user_id and tower_sponsors.until > now()
                   then tower_sponsors.started_at else now() end,
      user_id = excluded.user_id;
    update public.orders set tower_no = v_no where id = v_order.id;
    update public.profiles set is_business = true,
      business_name = coalesce(nullif(v_order.business_name, ''), business_name)
    where id = v_order.user_id;
  elsif v_order.kind = 'billboard' then
    -- goes up just above the newest brick, for 7 days
    insert into public.billboards (user_id, order_ref, anchor_brick, line, until)
    values (v_order.user_id, v_order.reference, coalesce((select max(id) from public.bricks), 0),
            nullif(v_order.inscription, ''), now() + interval '7 days')
    on conflict (order_ref) do nothing;
    update public.profiles set is_business = true,
      business_name = coalesce(nullif(v_order.business_name, ''), business_name)
    where id = v_order.user_id;
  elsif v_order.kind = 'business' then
    update public.profiles set
      is_business = true,
      business_name = coalesce(nullif(v_order.business_name, ''), business_name),
      business_until = greatest(coalesce(business_until, now()), now()) + interval '30 days'
    where id = v_order.user_id;
  elsif v_order.kind = 'supporter' then
    update public.profiles set
      supporter_until = greatest(coalesce(supporter_until, now()), now()) + interval '30 days',
      freezes = least(5, freezes + 1)
    where id = v_order.user_id;
  elsif v_order.kind = 'freeze' then
    update public.profiles set freezes = least(5, freezes + 1) where id = v_order.user_id;
  elsif v_order.kind = 'gift' then
    v_brick := public.place_gift_brick(v_order.user_id, v_order.color, v_order.finish, v_order.inscription, v_order.gift_note);
  else
    v_brick := public.apply_paid_extras(v_order.user_id, v_order.color, v_order.finish, v_order.inscription);
    if v_order.photo_path is not null then
      update public.bricks set photo_url = v_order.photo_path, photo_status = 'pending', is_premium = true where id = v_brick.id;
    end if;
  end if;

  update public.orders set status = 'paid', paid_at = now(), brick_id = v_brick.id
  where id = v_order.id returning * into v_order;
  return v_order;
end;
$function$;
