# Daily Brick: draws the real 2D wall exactly as the app does, from a list of bricks, without the internet.
# It opens the site's own index.html in Chrome, with the database swapped for the bricks given here,
# and saves the wall canvas as a big picture plus where every brick sits on it.
#   bricks: [[color, finish or None, message or None, day offset from `date` (0 = today), country or None], ...] oldest first
#   capture(bricks, total, date, png_path) -> {'w', 'h', 'scale', 'rects': [[x, y, w, h], ...] per brick, 'next': [x, y, w, h], 'bg': '#071820'}
import os, json, asyncio, threading, functools, socket, http.server, datetime, base64

KIT = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(KIT)

STUB = r"""
(function () {
  var D = window.__DB_WALL || { bricks: [], total: 0 };
  // optional demo builder (for filming the app): logged in, with a streak, and placing a brick works offline
  var U = D.demo ? { id: 'demo-user', email: 'builder@daily-brick.com', user_metadata: { display_name: D.demo.name } } : null;
  var P = D.demo ? Object.assign({ id: 'demo-user', display_name: D.demo.name, current_streak: 0, longest_streak: 0, last_brick_date: null }, D.demo.profile || {}) : null;
  var placed = 0;
  function today() { return new Date().toISOString().slice(0, 10); }
  function rpc(name, a) {
    if (name === 'place_brick' && U) {
      D.bricks.push({ id: D.bricks.length + 1, color: a.p_color, finish: 'plain', message: a.p_message, user_id: U.id, placed_on: today(), biz: false, gift: false, profiles: {} });
      D.total++; placed++; P.current_streak = (P.current_streak || 0) + 1; P.longest_streak = Math.max(P.longest_streak || 0, P.current_streak); P.last_brick_date = today();
      return { data: { ok: true }, error: null };
    }
    return { data: null, error: null };
  }
  window.__dbDemo = { user: U, profile: P };
  function result(table, sel, opts) {
    if (table === 'bricks' && opts.head) return { data: null, error: null, count: placed };
    if (table === 'profiles' && opts.single && P) return { data: P, error: null };
    if (table === 'bricks' && /color/.test(sel || '')) return { data: D.bricks.slice().reverse(), error: null };
    if (table === 'wall_stats') return { data: { total_bricks: D.total }, error: null };
    return { data: opts.single ? null : [], error: null };
  }
  function query(table) {
    var st = { sel: '', head: false, single: false };
    var q = new Proxy({}, { get: function (o, k) {
      if (k === 'then') return function (res, rej) { return Promise.resolve(result(table, st.sel, st)).then(res, rej); };
      if (k === 'select') return function (s, o2) { st.sel = s || ''; if (o2 && o2.head) st.head = true; return q; };
      if (k === 'single' || k === 'maybeSingle') return function () { st.single = true; return q; };
      return function () { return q; };
    } });
    return q;
  }
  var chan = new Proxy({}, { get: function (o, k) { return function () { return chan; }; } });
  window.supabase = { createClient: function () { return {
    from: query,
    rpc: function (n, a) { return Promise.resolve(rpc(n, a || {})); },
    channel: function () { return chan; }, removeChannel: function () {},
    storage: { from: function () { return { getPublicUrl: function () { return { data: { publicUrl: '' } }; }, upload: function () { return Promise.resolve({ error: 'offline' }); } }; } },
    auth: {
      getSession: function () { return Promise.resolve({ data: { session: U ? { user: U } : null }, error: null }); },
      getUser: function () { return Promise.resolve({ data: { user: U }, error: null }); },
      onAuthStateChange: function () { return { data: { subscription: { unsubscribe: function () {} } } }; },
      signOut: function () { return Promise.resolve({}); }
    }
  }; } };
})();
"""

def _fonts_css(port):
    css = ''
    for fam, file, wgts in (('Figtree', 'figtree', (400, 500, 600, 700)), ('Cinzel', 'cinzel', (500, 700, 800)), ('IBM Plex Mono', 'ibm-plex-mono', (500, 600))):
        for wgt in wgts:
            css += f"@font-face{{font-family:'{fam}';font-weight:{wgt};src:url(http://127.0.0.1:{port}/adkit/fonts/{file}-latin-{wgt}-normal.woff2) format('woff2');}}\n"
    return css

def _serve():
    sock = socket.socket(); sock.bind(('127.0.0.1', 0)); port = sock.getsockname()[1]; sock.close()
    class Q(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a): pass
    h = functools.partial(Q, directory=ROOT)
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', port), h); threading.Thread(target=srv.serve_forever, daemon=True).start()
    return port

def _rows(bricks, date):
    day0 = datetime.date.fromisoformat(date); rows = []
    for i, b in enumerate(bricks):
        col, fin, msg, off = b[0], b[1] if len(b) > 1 else None, b[2] if len(b) > 2 else None, b[3] if len(b) > 3 else 0
        cc = b[4] if len(b) > 4 else None
        rows.append({'id': i + 1, 'color': col, 'finish': fin or 'plain', 'message': msg, 'is_premium': False, 'photo_url': None, 'photo_status': None,
                     'user_id': None, 'placed_on': (day0 + datetime.timedelta(days=int(off or 0))).isoformat(), 'biz': False, 'gift': False, 'country': cc,
                     'profiles': {'longest_streak': 0, 'country': cc}})
    return rows

async def open_app(p, bricks, total, date, viewport=(1100, 1000), scale=2, demo=None, wall_zoom=0, mobile=False):
    """Opens the real app offline in Playwright p. Returns (browser, page). demo = {'name', 'profile': {...}} logs a demo builder in."""
    port = _serve(); base = f'http://127.0.0.1:{port}'
    html = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()
    # let the kit read where each brick was drawn
    html = html.replace('wallPos = pos;', 'wallPos = pos; window.__dbPos = pos; window.__dbLH = H; window.__dbDrawn = (window.__dbDrawn || 0) + 1;', 1)
    data = '<script>window.__DB_WALL = ' + json.dumps({'bricks': _rows(bricks, date), 'total': total, 'demo': demo}) + ';</script>'
    html = html.replace('<head>', '<head>' + data, 1)
    if demo: html = html.replace('setTimeout(startPopups, 1500);', '', 1)   # no pop-ups while filming
    exe = '/usr/bin/google-chrome' if os.path.exists('/usr/bin/google-chrome') else None
    br = await p.chromium.launch(executable_path=exe, args=['--no-sandbox'])
    ctx = await br.new_context(viewport={'width': viewport[0], 'height': viewport[1]}, device_scale_factor=scale, is_mobile=mobile, has_touch=mobile)
    await ctx.add_init_script("try{localStorage.setItem('db_wall_zoom','%d');localStorage.setItem('db_seen_welcome','1')}catch(e){}" % wall_zoom)
    async def route(r):
        u = r.request.url
        if u.startswith(base):
            path = u[len(base):].split('?')[0]
            if path in ('/', '/index.html'): return await r.fulfill(status=200, content_type='text/html', body=html)
            if path.endswith('sw.js'): return await r.fulfill(status=404, body='')
            return await r.continue_()
        if 'supabase-js' in u: return await r.fulfill(status=200, content_type='application/javascript', body=STUB)
        if 'fonts.googleapis.com' in u: return await r.fulfill(status=200, content_type='text/css', body=_fonts_css(port))
        return await r.abort()
    await ctx.route('**/*', route)
    pg = await ctx.new_page()
    await pg.goto(base + '/', wait_until='domcontentloaded')
    await pg.wait_for_function('window.__dbDrawn >= 1', timeout=30000)
    await pg.evaluate('document.fonts.ready'); await pg.wait_for_timeout(1200)
    return br, pg

async def _capture(bricks, total, date, png):
    from playwright.async_api import async_playwright
    async with async_playwright() as p:
        br, pg = await open_app(p, bricks, total, date)
        info = await pg.evaluate("""() => {
            var cv = document.getElementById('wall'), n = (window.__DB_WALL.bricks || []).length, pos = window.__dbPos, out = [];
            for (var i = 0; i <= n; i++) { var q = pos(i); out.push([q.x + 2, q.y + 2, 76, 36]); }
            return { w: cv.width, h: cv.height, lw: 1040, lh: window.__dbLH, rects: out, url: cv.toDataURL('image/png') };
        }""")
        await br.close()
    open(png, 'wb').write(base64.b64decode(info['url'].split(',', 1)[1]))
    sc = info['w'] / info['lw']
    rects = [[r[0] * sc, r[1] * sc, r[2] * sc, r[3] * sc] for r in info['rects']]
    return {'w': info['w'], 'h': info['h'], 'scale': sc, 'rects': rects[:-1], 'next': rects[-1], 'bg': '#071820'}

def capture(bricks, total, date, png):
    return asyncio.run(_capture(bricks, total, date, png))

if __name__ == '__main__':
    import sys
    w = json.load(open(sys.argv[1])); w = w.get('wall', w) if isinstance(w, dict) else w
    r = capture(w, len(w), sys.argv[3] if len(sys.argv) > 3 else datetime.date.today().isoformat(), sys.argv[2])
    print(r['w'], r['h'], len(r['rects']), r['rects'][-1])
