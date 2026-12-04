# Daily Brick ad kit (not part of the website)

Makes the daily short video with 3D Brix and captions for every platform.

    python3 adkit/daily.py stats.json OUT_DIR en-us-ryan-high.onnx

Needs: Python with numpy, scipy, pillow, piper-tts, playwright; Chrome or Playwright's Chromium; ffmpeg.
Voice: https://github.com/rhasspy/piper/releases/download/v0.0.2/voice-en-us-ryan-high.tar.gz

Brix (the 3D presenter) is switched off for now: videos show the wall with the text near the middle. Set DB_BRIX=1 to bring him back.

Real 2D wall: `adkit/wall2d.py` draws the wall exactly as the app's own `index.html` does (offline: the database is swapped for the bricks in stats.json, fonts come from `adkit/fonts`). When stats.json has `"wall"` (every brick, oldest first, as `[color, finish, message, day offset from today, country]`) on a date in `WALL2D_DAYS` (top of daily.py), the video is built around the real wall: a tour of the wall, the backgrounds, the secret-word letter bricks, and on Sunday a real time-lapse of the week. `DB_WALL2D=1` forces it on any day.

App video: with `"video": "app"` in stats.json (plus `"wall"`), the kit films the real app on a phone screen (`adkit/appfilm.py`: a demo builder picks a colour, writes a word, places the brick, hits a 7-day streak and gets the invite pop-up) in front of the real wall. Files are named `DailyBrick_DATE_App.mp4`, `_App_TikTok.mp4`, `_App_YouTube.mp4`.
