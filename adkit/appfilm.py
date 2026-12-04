# Daily Brick: films the real app on a phone-sized screen, offline, for the "how it works" video.
# A demo builder (on a 6-day streak) opens the app, picks a colour, writes a word, places the brick,
# hits a 7-day streak and gets the invite-a-friend pop-up. Everything on screen is the app's own index.html.
#   film(bricks, total, date, out_dir, word) -> {'size': [w, h], 'segments': {name: [[t, jpg], ...]}, 'taps': {name: [[t, x, y], ...]}}
import os, sys, json, time, asyncio, datetime
KIT = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, KIT)
import wall2d

VW, VH, SCALE = 390, 844, 2

async def _film(bricks, total, date, out, word):
    from playwright.async_api import async_playwright
    os.makedirs(out, exist_ok=True)
    yday = (datetime.date.today() - datetime.timedelta(days=1)).isoformat()   # the app checks streaks against the browser's own date
    segs, taps = {}, {}
    async with async_playwright() as p:
        br, pg = await wall2d.open_app(p, bricks, total, date, viewport=(VW, VH), scale=SCALE, mobile=True, wall_zoom=2,
                                      demo={'name': 'Thandi', 'profile': {'current_streak': 6, 'longest_streak': 6, 'last_brick_date': yday}})
        await pg.wait_for_timeout(1500)
        state = {'stop': False, 'name': None, 't0': 0}
        async def rec(name):
            fr = segs.setdefault(name, []); k = 0
            while not state['stop']:
                t = time.time() - state['t0']; fn = os.path.join(out, f'{name}_{k:04d}.jpg'); k += 1
                await pg.screenshot(path=fn, type='jpeg', quality=88); fr.append([round(t, 3), fn])
        async def segment(name, actions, tail=0.4):
            state.update(stop=False, name=name, t0=time.time()); taps[name] = []
            task = asyncio.create_task(rec(name))
            await actions(); await pg.wait_for_timeout(int(tail * 1000))
            state['stop'] = True; await task
        async def tap(sel):
            box = await pg.evaluate(f"(() => {{ var r = document.querySelector({json.dumps(sel)}).getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; }})()")
            taps[state['name']].append([round(time.time() - state['t0'], 3), box[0] / VW, box[1] / VH])
            await pg.wait_for_timeout(250)
            await pg.evaluate(f"document.querySelector({json.dumps(sel)}).click()")
        async def glide(js_target, ms):
            await pg.evaluate("""([y, ms]) => new Promise(res => { var y0 = scrollY, t0 = performance.now();
                function step(t) { var u = Math.min(1, (t - t0) / ms); u = u * u * (3 - 2 * u); scrollTo(0, y0 + (y - y0) * u); if (u < 1) requestAnimationFrame(step); else res(); }
                requestAnimationFrame(step); })""", [await pg.evaluate(js_target), ms])

        async def home():
            await pg.wait_for_timeout(500)
            await glide("document.getElementById('wallwrap').getBoundingClientRect().top + scrollY - 150", 2200)
        await segment('home', home)

        async def open_place():
            await tap('.tab[data-tab=place]'); await pg.wait_for_timeout(500)
            await glide("document.getElementById('prev').getBoundingClientRect().top + scrollY - 90", 700)
        await segment('open', open_place, .6)

        async def pick():
            await tap('#swatches > *:nth-child(9)'); await pg.wait_for_timeout(500)
            await glide("document.getElementById('inscr').getBoundingClientRect().top + scrollY - 330", 1200)
            await tap('#inscr'); await pg.focus('#inscr')
            for ch in word: await pg.keyboard.type(ch); await pg.wait_for_timeout(170)
            await pg.wait_for_timeout(300)
            await glide("document.getElementById('placeBtn').getBoundingClientRect().top + scrollY - 520", 600)
        await segment('pick', pick, .5)

        async def place():
            await tap('#placeBtn'); await pg.wait_for_timeout(700)
            await glide("document.getElementById('wallwrap').getBoundingClientRect().top + scrollY - 140", 900); await pg.wait_for_timeout(1000)
        await segment('place', place, .2)

        async def invite():
            await pg.wait_for_function("!document.getElementById('pop').hidden", timeout=6000); await pg.wait_for_timeout(2200)
        await segment('invite', invite, .2)
        await br.close()
    return {'size': [VW * SCALE, VH * SCALE], 'segments': segs, 'taps': taps}

def film(bricks, total, date, out, word='LEKKER'):
    return asyncio.run(_film(bricks, total, date, out, word))

if __name__ == '__main__':
    w = json.load(open(sys.argv[1])); w = w.get('wall', w) if isinstance(w, dict) else w
    r = film(w, len(w), datetime.date.today().isoformat(), sys.argv[2])
    print({k: (len(v), v[-1][0]) for k, v in r['segments'].items()}, r['taps'])
