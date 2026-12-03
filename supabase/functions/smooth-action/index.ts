// Daily Brick - "payments" server function (Supabase Edge Function)
//
// Its jobs:
//   payments  - start a payment (prices are set HERE, never in the app) with an iKhokha iK Pay link,
//               and check with iKhokha that it was paid before anything is added
//   webhook   - iKhokha tells us when a payment link was paid (backup in case the app closed);
//               we never trust the message itself, we always ask iKhokha for the real status
//   reminders - every hour the database asks us to send that hour's daily brick reminders
//
// Secrets (Supabase > Edge Functions > Secrets): IKHOKHA_APP_ID (Application Key ID) and
// IKHOKHA_APP_SECRET (Application Key Secret), both from iK Dashboard > Integrations > Payment API.

import { createClient } from 'npm:@supabase/supabase-js@2';

// iKhokha Application Key IDs start with "IK". If the two secrets were saved the wrong way round, swap them.
const IK_A = (Deno.env.get('IKHOKHA_APP_ID') ?? '').trim();
const IK_B = (Deno.env.get('IKHOKHA_APP_SECRET') ?? '').trim();
const IK_SWAP = /^IK[A-Z0-9]+$/.test(IK_B) && !/^IK[A-Z0-9]+$/.test(IK_A);
const IK_APP_ID = IK_SWAP ? IK_B : IK_A;
const IK_SECRET = IK_SWAP ? IK_A : IK_B;
const IK_BASE = 'https://api.ikhokha.com';
const SITE = 'https://daily-brick.vercel.app';
const SUPABASE_URL = Deno.env.get('SUPABASE_URL') ?? '';

function serverKey(): string {
  try {
    const keys = JSON.parse(Deno.env.get('SUPABASE_SECRET_KEYS') ?? '{}');
    if (keys.default) return keys.default;
  } catch (_) { /* fall back below */ }
  return Deno.env.get('SUPABASE_SERVICE_ROLE_KEY') ?? '';
}
const admin = createClient(SUPABASE_URL, serverKey(), { auth: { persistSession: false } });

// Prices in cents (rand). 1900 = R19.00
const PRICE_FINISH = 1900;
const PRICE_INSCRIPTION = 0;      // writing on the brick is free
const PRICE_PHOTO = 1900;
const PRICE_BUSINESS = 8900; // R89 for 30 days of the old business plan (no longer sold)
const PRICE_TOWER = 9900;    // R99 for 30 days of sponsoring one tower
const PRICE_BILLBOARD = 14900; // R149 for 7 days of a billboard on the 2D wall
const BILLBOARD_MAX = 2;       // at most this many billboards on the wall at once
const PRICE_FREEZE = 900;    // R9 per streak freeze
const PRICE_GIFT = 1900;     // R19 to place a gift brick for someone
const PRICE_SUPPORTER = 2900; // R29 for a 30-day supporter pass
const CURRENCY = 'ZAR';
const FINISHES = ['plain', 'gold', 'glaze', 'carved', 'flag'];
// Christmas finishes: only on sale from 15 November to 6 January (South African time)
const FESTIVE = ['snow', 'candy', 'lights'];
function festiveSeason(): boolean {
  const d = new Date(Date.now() + 2 * 3600 * 1000); // South African time (UTC+2)
  const m = d.getUTCMonth() + 1, day = d.getUTCDate();
  return (m === 11 && day >= 15) || m === 12 || (m === 1 && day <= 6);
}
const COLOR_RE = /^#[0-9A-Fa-f]{6}$/;

const cors = {
  'Access-Control-Allow-Origin': '*',
  'Access-Control-Allow-Headers': 'authorization, x-client-info, apikey, content-type',
  'Access-Control-Allow-Methods': 'POST, OPTIONS',
};
function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { ...cors, 'Content-Type': 'application/json' } });
}

// ================= iKhokha iK Pay API =================
// IK-SIGN = HMAC-SHA256(escape(path + body), AppSecret), as in iKhokha's own code samples
function ikEscape(s: string): string {
  return s.replace(/[\\"']/g, '\\$&').replace(/\u0000/g, '\\0');
}
async function ikSign(payload: string): Promise<string> {
  const key = await crypto.subtle.importKey('raw', new TextEncoder().encode(IK_SECRET), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']);
  const sig = await crypto.subtle.sign('HMAC', key, new TextEncoder().encode(payload));
  return [...new Uint8Array(sig)].map((b) => b.toString(16).padStart(2, '0')).join('');
}
async function ik(method: 'GET' | 'POST', pathAndQuery: string, body?: unknown): Promise<{ status: number; data: any }> {
  const text = body === undefined ? '' : JSON.stringify(body);
  const sign = await ikSign(ikEscape(pathAndQuery + text));
  const res = await fetch(IK_BASE + pathAndQuery, {
    method,
    headers: { 'Content-Type': 'application/json', Accept: 'application/json', 'IK-APPID': IK_APP_ID, 'IK-SIGN': sign },
    body: body === undefined ? undefined : text,
  });
  const raw = await res.text();
  let data: any = null;
  try { data = JSON.parse(raw); } catch (_) { data = { raw: raw.slice(0, 300) }; }
  return { status: res.status, data };
}
const PAID_WORDS = ['PAID', 'SUCCESS', 'SUCCESSFUL', 'COMPLETED', 'COMPLETE', 'APPROVED'];
async function ikStatus(reference: string, paylinkId: string | null): Promise<{ paid: boolean; amount: number | null; status: string }> {
  const tries: string[] = [];
  if (paylinkId) tries.push('/public-api/v1/api/getStatus/' + encodeURIComponent(paylinkId));
  tries.push('/public-api/v1/api/getStatus/external?externalReference=' + encodeURIComponent(reference));
  let last = 'unknown';
  for (const p of tries) {
    try {
      const r = await ik('GET', p);
      const d = Array.isArray(r.data) ? r.data[0] : r.data;
      if (r.status < 300 && d && d.status) {
        last = String(d.status).toUpperCase();
        if (PAID_WORDS.includes(last)) return { paid: true, amount: Number(d.amount) || null, status: last };
      }
    } catch (_) { /* try the next way */ }
  }
  return { paid: false, amount: null, status: last };
}

async function allowedText(text: string | null): Promise<boolean> {
  if (!text) return true;
  const { data, error } = await admin.rpc('message_allowed', { p: text });
  return !error && data === true;
}

// Save the order, ask iKhokha for a payment link, and send the app there.
async function startPayment(user: any, amount: number, order: Record<string, unknown>, description: string) {
  const reference = 'db' + crypto.randomUUID().replace(/-/g, '');
  // The owner (admin) account gets every paid option free, to show people what they look like
  const { data: me } = await admin.from('profiles').select('is_admin').eq('id', user.id).maybeSingle();
  const owner = me?.is_admin === true;
  const { error: orderErr } = await admin.from('orders').insert({
    user_id: user.id, reference, amount, currency: CURRENCY, provider: owner ? 'owner' : 'ikhokha', recurring: false, ...order,
  });
  if (orderErr) return json({ error: orderErr.message }, 500);
  if (owner) {
    const { data: done, error: fErr } = await admin.rpc('fulfill_order', { p_reference: reference, p_amount: amount, p_currency: CURRENCY });
    if (fErr || done?.status !== 'paid') return json({ error: fErr?.message || 'Could not add it.' }, 500);
    return json({ pay_url: `${SITE}/?paid=${reference}`, reference, amount, free: true });
  }
  const r = await ik('POST', '/public-api/v1/api/payment', {
    entityID: IK_APP_ID,
    externalEntityID: user.id,
    amount,
    currency: CURRENCY,
    requesterUrl: SITE,
    description: description.slice(0, 60),
    paymentReference: reference,
    mode: 'live',
    externalTransactionID: reference,
    urls: {
      callbackUrl: `${SUPABASE_URL}/functions/v1/smooth-action?ik=hook&ref=${reference}`,
      successPageUrl: `${SITE}/?paid=${reference}`,
      failurePageUrl: `${SITE}/?payfail=${reference}`,
      cancelUrl: `${SITE}/?paycancel=${reference}`,
    },
  });
  const d = r.data ?? {};
  if (r.status >= 300 || !d.paylinkUrl) {
    console.log('ikhokha create failed', r.status, JSON.stringify(d).slice(0, 300));
    await admin.from('orders').update({ status: 'failed' }).eq('reference', reference);
    return json({ error: 'Card payments could not be started right now. Please try again in a few minutes.' }, 502);
  }
  await admin.from('orders').update({ paylink_id: d.paylinkID ?? null }).eq('reference', reference);
  return json({ pay_url: d.paylinkUrl, reference, amount });
}

async function verifyAndFulfill(reference: string) {
  const { data: order } = await admin.from('orders').select('*').eq('reference', reference).maybeSingle();
  if (!order) return { ok: false, message: 'Order not found.' };
  const extra = async (o: any) => {
    let gift_code: string | null = null;
    if (o.kind === 'gift' && o.brick_id) {
      const { data: g } = await admin.from('gifts').select('code').eq('brick_id', o.brick_id).maybeSingle();
      gift_code = g?.code ?? null;
    }
    return { kind: o.kind, gift_code, to_name: o.kind === 'gift' ? o.inscription : null, tower_no: o.tower_no ?? null };
  };
  if (order.status === 'paid') return { ok: true, message: 'Paid', ...(await extra(order)) };
  const st = await ikStatus(reference, order.paylink_id);
  if (!st.paid) return { ok: false, message: st.status === 'unknown' ? 'Could not check the payment yet.' : 'The payment was not completed.' };
  const { data, error } = await admin.rpc('fulfill_order', { p_reference: reference, p_amount: st.amount ?? order.amount, p_currency: CURRENCY });
  if (error) return { ok: false, message: error.message };
  if (data?.status !== 'paid') return { ok: false, message: 'The payment amount did not match.' };
  await admin.from('orders').update({ live: true }).eq('reference', reference);
  return { ok: true, message: 'Paid', ...(await extra(data)) };
}

// ================= Push reminders (Web Push: VAPID + aes128gcm) =================
// @push-start
const PUSH_SUBJECT = 'https://daily-brick.vercel.app';
const enc = new TextEncoder();

function b64u(bytes: Uint8Array): string {
  let s = '';
  for (const b of bytes) s += String.fromCharCode(b);
  return btoa(s).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}
function fromB64u(str: string): Uint8Array {
  const s = str.replace(/-/g, '+').replace(/_/g, '/') + '==='.slice((str.length + 3) % 4);
  const bin = atob(s);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}
function concat(...parts: Uint8Array[]): Uint8Array {
  const out = new Uint8Array(parts.reduce((n, p) => n + p.length, 0));
  let o = 0;
  for (const p of parts) { out.set(p, o); o += p.length; }
  return out;
}
async function hmac(key: Uint8Array, data: Uint8Array): Promise<Uint8Array> {
  const k = await crypto.subtle.importKey('raw', key, { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']);
  return new Uint8Array(await crypto.subtle.sign('HMAC', k, data));
}

// Encrypt a message for one browser (RFC 8291, aes128gcm)
async function encryptPayload(uaPublicB64: string, authB64: string, plaintext: Uint8Array,
  fixed?: { salt: Uint8Array; keyPair: CryptoKeyPair }): Promise<Uint8Array> {
  const uaPublic = fromB64u(uaPublicB64);
  const authSecret = fromB64u(authB64);
  const keyPair = fixed?.keyPair ?? await crypto.subtle.generateKey({ name: 'ECDH', namedCurve: 'P-256' }, true, ['deriveBits']) as CryptoKeyPair;
  const asPublic = new Uint8Array(await crypto.subtle.exportKey('raw', keyPair.publicKey));
  const uaKey = await crypto.subtle.importKey('raw', uaPublic, { name: 'ECDH', namedCurve: 'P-256' }, false, []);
  const ecdhSecret = new Uint8Array(await crypto.subtle.deriveBits({ name: 'ECDH', public: uaKey }, keyPair.privateKey, 256));
  const prkKey = await hmac(authSecret, ecdhSecret);
  const ikm = await hmac(prkKey, concat(enc.encode('WebPush: info\0'), uaPublic, asPublic, new Uint8Array([1])));
  const salt = fixed?.salt ?? crypto.getRandomValues(new Uint8Array(16));
  const prk = await hmac(salt, ikm);
  const cek = (await hmac(prk, concat(enc.encode('Content-Encoding: aes128gcm\0'), new Uint8Array([1])))).slice(0, 16);
  const nonce = (await hmac(prk, concat(enc.encode('Content-Encoding: nonce\0'), new Uint8Array([1])))).slice(0, 12);
  const aes = await crypto.subtle.importKey('raw', cek, 'AES-GCM', false, ['encrypt']);
  const cipher = new Uint8Array(await crypto.subtle.encrypt({ name: 'AES-GCM', iv: nonce, tagLength: 128 }, aes, concat(plaintext, new Uint8Array([2]))));
  const rs = new Uint8Array([0, 0, 16, 0]); // record size 4096
  return concat(salt, rs, new Uint8Array([asPublic.length]), asPublic, cipher);
}

// Sign the VAPID token that proves the message comes from Daily Brick (RFC 8292)
async function vapidHeader(endpoint: string, publicB64: string, privateKey: CryptoKey): Promise<string> {
  const header = b64u(enc.encode(JSON.stringify({ typ: 'JWT', alg: 'ES256' })));
  const claims = b64u(enc.encode(JSON.stringify({
    aud: new URL(endpoint).origin, exp: Math.floor(Date.now() / 1000) + 12 * 3600, sub: PUSH_SUBJECT,
  })));
  const sig = new Uint8Array(await crypto.subtle.sign({ name: 'ECDSA', hash: 'SHA-256' }, privateKey, enc.encode(header + '.' + claims)));
  return `vapid t=${header}.${claims}.${b64u(sig)}, k=${publicB64}`;
}

type PushSub = { endpoint: string; p256dh: string; auth: string };
async function sendPush(sub: PushSub, message: Record<string, string>, vapid: { publicB64: string; privateKey: CryptoKey }): Promise<number> {
  const body = await encryptPayload(sub.p256dh, sub.auth, enc.encode(JSON.stringify(message)));
  const res = await fetch(sub.endpoint, {
    method: 'POST',
    headers: {
      Authorization: await vapidHeader(sub.endpoint, vapid.publicB64, vapid.privateKey),
      'Content-Encoding': 'aes128gcm',
      'Content-Type': 'application/octet-stream',
      TTL: '43200',
      Urgency: 'normal',
    },
    body,
  });
  await res.body?.cancel();
  return res.status;
}
// @push-end

// Daily Brick's own VAPID keys: made once, kept in app_secrets (only the server can read it)
let vapidCache: { publicB64: string; privateKey: CryptoKey } | null = null;
async function getVapid() {
  if (vapidCache) return vapidCache;
  let { data } = await admin.from('app_secrets').select('name,value').in('name', ['vapid_public', 'vapid_private']);
  if (!data || data.length < 2) {
    const kp = await crypto.subtle.generateKey({ name: 'ECDSA', namedCurve: 'P-256' }, true, ['sign', 'verify']) as CryptoKeyPair;
    const pub = b64u(new Uint8Array(await crypto.subtle.exportKey('raw', kp.publicKey)));
    const priv = JSON.stringify(await crypto.subtle.exportKey('jwk', kp.privateKey));
    await admin.from('app_secrets').upsert(
      [{ name: 'vapid_public', value: pub }, { name: 'vapid_private', value: priv }],
      { onConflict: 'name', ignoreDuplicates: true });
    ({ data } = await admin.from('app_secrets').select('name,value').in('name', ['vapid_public', 'vapid_private']));
  }
  const get = (n: string) => data!.find((r: any) => r.name === n)!.value;
  const privateKey = await crypto.subtle.importKey('jwk', JSON.parse(get('vapid_private')), { name: 'ECDSA', namedCurve: 'P-256' }, false, ['sign']);
  vapidCache = { publicB64: get('vapid_public'), privateKey };
  return vapidCache;
}

const MILESTONES: Record<number, string> = { 7: 'a free Glazed brick', 30: 'a free Gold brick', 100: 'a free Carved brick', 365: 'a golden outline on all your bricks' };
function reminderText(streak: number, last: string | null, freezes: number) {
  const today = new Date().toISOString().slice(0, 10);
  const gap = last ? Math.round((Date.parse(today) - Date.parse(last)) / 864e5) : 99;
  const alive = streak > 0 && (gap <= 1 || (gap - 1 <= 3 && freezes >= gap - 1));
  if (!alive) return { title: 'Your brick is waiting', body: 'Place today\'s free brick and start a new streak.', url: '/#place' };
  const next = streak + 1;
  if (MILESTONES[next]) return { title: `One brick from ${next} days!`, body: `Place today's brick to reach a ${next}-day streak and earn ${MILESTONES[next]}.`, url: '/#place' };
  return { title: `Keep your ${streak}-day streak going`, body: 'Your brick for today is still waiting. It only takes a second.', url: '/#place' };
}

async function sendDueReminders() {
  const hour = new Date().getUTCHours();
  const { data: due, error } = await admin.rpc('due_reminders', { p_hour: hour });
  if (error) return { ok: false, error: error.message };
  const vapid = await getVapid();
  const today = new Date().toISOString().slice(0, 10);
  let sent = 0, removed = 0;
  const rows = due ?? [];
  for (let i = 0; i < rows.length; i += 20) {
    await Promise.all(rows.slice(i, i + 20).map(async (r: any) => {
      try {
        const status = await sendPush(r, reminderText(r.current_streak, r.last_brick_date, r.freezes), vapid);
        if (status === 404 || status === 410) { await admin.from('push_subscriptions').delete().eq('id', r.id); removed++; return; }
        if (status >= 200 && status < 300) {
          sent++;
          await admin.from('push_subscriptions').update({ last_sent_on: today }).eq('id', r.id);
        }
      } catch (_) { /* try again next day */ }
    }));
  }
  return { ok: true, hour, due: rows.length, sent, removed };
}

Deno.serve(async (req) => {
  if (req.method === 'OPTIONS') return new Response('ok', { headers: cors });
  if (req.method !== 'POST') return json({ error: 'Method not allowed' }, 405);

  const url = new URL(req.url);
  const raw = await req.text();

  // ---- iKhokha webhook: a payment link was paid (or failed). We check the real status with iKhokha. ----
  if (url.searchParams.get('ik') === 'hook') {
    let ref = url.searchParams.get('ref') ?? '';
    try { const b = JSON.parse(raw || '{}'); if (!ref && b.externalTransactionID) ref = String(b.externalTransactionID); } catch (_) { /* ignore */ }
    if (/^db[0-9a-f]{32}$/.test(ref) && IK_APP_ID && IK_SECRET) {
      try { await verifyAndFulfill(ref); } catch (_) { /* the app checks again when the person returns */ }
    }
    return json({ received: true });
  }

  // ---- Hourly reminder run and owner checks (called by the database) ----
  const cronSecret = req.headers.get('x-cron-secret');
  if (cronSecret) {
    const { data: s } = await admin.from('app_secrets').select('value').eq('name', 'cron').maybeSingle();
    if (!s || s.value !== cronSecret) return json({ error: 'Not allowed' }, 401);
    let b: any = {};
    try { b = JSON.parse(raw || '{}'); } catch (_) { /* reminders */ }
    if (b.action === 'ik-test') {
      // Makes a R5 payment link that nobody pays, to prove the keys and signing work. Never returns the keys.
      if (!IK_APP_ID || !IK_SECRET) return json({ ok: false, error: 'IKHOKHA_APP_ID or IKHOKHA_APP_SECRET is missing' });
      const ref = 'dbtest' + crypto.randomUUID().replace(/-/g, '').slice(0, 20);
      const r = await ik('POST', '/public-api/v1/api/payment', {
        entityID: IK_APP_ID, externalEntityID: 'selftest', amount: 500, currency: CURRENCY, requesterUrl: SITE,
        description: 'Daily Brick connection test (do not pay)', paymentReference: ref, mode: 'live', externalTransactionID: ref,
        urls: { callbackUrl: `${SUPABASE_URL}/functions/v1/smooth-action?ik=hook&ref=${ref}`, successPageUrl: `${SITE}/?paid=${ref}`,
          failurePageUrl: `${SITE}/?payfail=${ref}`, cancelUrl: `${SITE}/?paycancel=${ref}` },
      });
      const st = r.data?.paylinkID ? await ik('GET', '/public-api/v1/api/getStatus/' + encodeURIComponent(r.data.paylinkID)) : null;
      return json({ ok: r.status < 300 && !!r.data?.paylinkUrl, http: r.status, responseCode: r.data?.responseCode ?? null,
        message: r.data?.message ?? null, link: r.data?.paylinkUrl ?? null, statusHttp: st?.status ?? null, statusBody: st?.data ?? null,
        appIdLength: IK_APP_ID.length, secretLength: IK_SECRET.length, swapped: IK_SWAP, other: r.status >= 300 ? r.data : undefined });
    }
    return json(await sendDueReminders());
  }

  // ---- Requests from the app: must be a logged-in user ----
  const token = (req.headers.get('Authorization') ?? '').replace(/^Bearer\s+/i, '');
  const { data: u, error: authErr } = await admin.auth.getUser(token);
  if (authErr || !u?.user) return json({ error: 'Please log in first.' }, 401);
  const user = u.user;

  let body: any = {};
  try { body = JSON.parse(raw || '{}'); } catch (_) { return json({ error: 'Bad request' }, 400); }

  if (body.action === 'delete-account') {
    if (body.confirm !== 'DELETE') return json({ error: 'Type DELETE to confirm.' }, 400);
    // remove the user's photos and logos from storage
    const bucket = admin.storage.from('brick-photos');
    for (let round = 0; round < 20; round++) {
      const { data: files } = await bucket.list(user.id, { limit: 100 });
      if (!files || !files.length) break;
      await bucket.remove(files.map((f: any) => `${user.id}/${f.name}`));
    }
    const { error: prepErr } = await admin.rpc('prepare_account_deletion', { p_user: user.id });
    if (prepErr) return json({ error: prepErr.message }, 500);
    const { error: delErr } = await admin.auth.admin.deleteUser(user.id);
    if (delErr) return json({ error: delErr.message }, 500);
    return json({ ok: true });
  }

  if (body.action === 'push-key') {
    return json({ key: (await getVapid()).publicB64 });
  }

  if (body.action === 'test-push') {
    const { data: subs } = await admin.from('push_subscriptions').select('id,endpoint,p256dh,auth').eq('user_id', user.id);
    if (!subs || !subs.length) return json({ error: 'Turn on reminders first.' }, 400);
    const vapid = await getVapid();
    let ok = 0;
    for (const s of subs) {
      const status = await sendPush(s, { title: 'Reminders are working', body: 'This is how your daily brick reminder will look.', url: '/#place' }, vapid);
      if (status === 404 || status === 410) await admin.from('push_subscriptions').delete().eq('id', s.id);
      else if (status >= 200 && status < 300) ok++;
    }
    return ok ? json({ ok: true, sent: ok }) : json({ error: 'The test reminder could not be delivered. Turn reminders off and on again.' }, 502);
  }

  if (body.action === 'verify') {
    const reference = String(body.reference ?? '');
    const { data: order } = await admin.from('orders').select('user_id').eq('reference', reference).maybeSingle();
    if (!order || order.user_id !== user.id) return json({ error: 'Order not found.' }, 404);
    const result = await verifyAndFulfill(reference);
    return json(result, result.ok ? 200 : 402);
  }

  // Plans are 30-day passes now: nothing renews by itself, so there is nothing to cancel.
  if (body.action === 'cancel-sub' || body.action === 'manage-sub') {
    return json({ error: 'Plans don\'t renew by themselves any more, so there is nothing to cancel. Your plan simply ends after 30 days.' }, 400);
  }

  if (!IK_APP_ID || !IK_SECRET) return json({ error: 'Card payments are not set up yet. Please try again later.' }, 503);

  if (body.action === 'supporter') {
    return await startPayment(user, PRICE_SUPPORTER, { color: '#5fd6c4', kind: 'supporter' }, 'Daily Brick Supporter pass (30 days)');
  }

  // ---- gift a brick: place a brick for someone else, with their name and a message ----
  if (body.action === 'gift') {
    const to = String(body.to_name ?? '').trim(), note = String(body.note ?? '').trim();
    const { data: problem } = await admin.rpc('gift_check', { p_user: user.id, p_to: to, p_note: note });
    if (problem) return json({ error: problem }, 400);
    let finish = FINISHES.includes(body.finish) || FESTIVE.includes(body.finish) ? body.finish : 'plain';
    if (FESTIVE.includes(finish) && !festiveSeason()) finish = 'plain';
    if (finish === 'flag') {
      const { data: prof } = await admin.from('profiles').select('country').eq('id', user.id).maybeSingle();
      if (!prof?.country) finish = 'plain';
    }
    const color = COLOR_RE.test(String(body.color ?? '')) ? String(body.color) : '#d9714e';
    return await startPayment(user, PRICE_GIFT, { color, finish, kind: 'gift', inscription: to, gift_note: note || null },
      'Daily Brick gift brick');
  }

  if (body.action === 'freeze') {
    const { data: prof } = await admin.from('profiles').select('freezes').eq('id', user.id).maybeSingle();
    if ((prof?.freezes ?? 0) >= 5) return json({ error: 'You already have the most freezes you can hold (5).' }, 400);
    return await startPayment(user, PRICE_FREEZE, { color: '#5fd6c4', kind: 'freeze' }, 'Daily Brick streak freeze');
  }

  if (body.action === 'business') {
    return json({ error: 'The Business plan has been replaced by tower sponsorship. Pick a tower on the Plans screen.' }, 400);
  }

  if (body.action === 'tower') {
    const tower_no = Math.floor(Number(body.tower_no));
    const { data: built } = await admin.rpc('towers_built');
    const maxTower = Number(built ?? 0);
    if (!Number.isFinite(tower_no) || tower_no < 1 || tower_no > maxTower) return json({ error: 'That tower is not built yet. Pick another one.' }, 400);
    const { data: held } = await admin.from('tower_sponsors').select('user_id,until').eq('tower_no', tower_no).maybeSingle();
    if (held && held.user_id !== user.id && new Date(held.until) > new Date()) return json({ error: 'Another business already sponsors that tower. Pick a free one.' }, 400);
    const { data: prof } = await admin.from('profiles').select('business_name').eq('id', user.id).maybeSingle();
    const business_name = String(body.business_name ?? prof?.business_name ?? '').replace(/\s+/g, ' ').trim().slice(0, 24);
    if (!business_name) return json({ error: 'Enter your business name first.' }, 400);
    if (!(await allowedText(business_name))) return json({ error: 'That business name isn\'t allowed. Please choose another.' }, 400);
    return await startPayment(user, PRICE_TOWER, { color: '#2fa89a', kind: 'tower', business_name, tower_no }, `Daily Brick tower ${tower_no} sponsorship (30 days)`);
  }

  // ---- billboard: one giant brick on the 2D wall for 7 days (at most BILLBOARD_MAX at once, one per business) ----
  if (body.action === 'billboard') {
    const { data: up } = await admin.from('billboards').select('user_id,until').eq('removed', false).gt('until', new Date().toISOString());
    const live = up ?? [];
    if (live.some((b: any) => b.user_id === user.id)) return json({ error: 'Your billboard is already on the wall. You can book the next one when it ends.' }, 400);
    if (live.length >= BILLBOARD_MAX) {
      const next = live.map((b: any) => b.until).sort()[0];
      const when = new Date(next).toLocaleDateString('en-ZA', { day: 'numeric', month: 'long', timeZone: 'Africa/Johannesburg' });
      return json({ error: `Both billboard spaces are taken right now. The next one frees up on ${when}.` }, 400);
    }
    const { data: prof } = await admin.from('profiles').select('business_name').eq('id', user.id).maybeSingle();
    const business_name = String(body.business_name ?? prof?.business_name ?? '').replace(/\s+/g, ' ').trim().slice(0, 24);
    if (!business_name) return json({ error: 'Enter your business name first.' }, 400);
    if (!(await allowedText(business_name))) return json({ error: 'That business name isn\'t allowed. Please choose another.' }, 400);
    const line = String(body.line ?? '').replace(/\s+/g, ' ').trim().slice(0, 40) || null;
    if (!(await allowedText(line))) return json({ error: 'That line of text isn\'t allowed. Please try something else.' }, 400);
    return await startPayment(user, PRICE_BILLBOARD, { color: '#d9714e', kind: 'billboard', business_name, inscription: line },
      'Daily Brick billboard on the wall (7 days)');
  }

  if (body.action === 'create') {
    if (FESTIVE.includes(body.finish) && !festiveSeason()) return json({ error: 'Christmas finishes are only available from 15 November to 6 January.' }, 400);
    const finish = FINISHES.includes(body.finish) || FESTIVE.includes(body.finish) ? body.finish : 'plain';
    if (finish === 'flag') {
      const { data: prof } = await admin.from('profiles').select('country').eq('id', user.id).maybeSingle();
      if (!prof?.country) return json({ error: 'Choose your country on the Me tab first, then pick the flag brick.' }, 400);
    }
    const color = COLOR_RE.test(String(body.color ?? '')) ? body.color : '#d9973a';
    const inscription = String(body.inscription ?? '').replace(/\s+/g, ' ').trim().slice(0, 12) || null;
    if (!(await allowedText(inscription))) return json({ error: 'That writing isn\'t allowed on the wall. Please try something else.' }, 400);
    const photoRaw = String(body.photo_path ?? '');
    const photoOk = new RegExp('^' + user.id + '/[0-9a-f-]{36}\\.jpg$').test(photoRaw);
    if (photoRaw && !photoOk) return json({ error: 'That photo could not be used. Please choose it again.' }, 400);
    const photo_path = photoOk ? photoRaw : null;
    const amount = (finish !== 'plain' ? PRICE_FINISH : 0) + (inscription ? PRICE_INSCRIPTION : 0) + (photo_path ? PRICE_PHOTO : 0);
    if (!amount) return json({ error: 'Choose a finish or a photo first.' }, 400);
    return await startPayment(user, amount, { color, finish, inscription, photo_path }, 'Daily Brick brick extras');
  }

  return json({ error: 'Unknown action' }, 400);
});
