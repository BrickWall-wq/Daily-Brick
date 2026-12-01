# Daily Brick ad kit (not part of the website)

Makes the daily short video with 3D Brix and captions for every platform.

    python3 adkit/daily.py stats.json OUT_DIR en-us-ryan-high.onnx

Needs: Python with numpy, scipy, pillow, piper-tts, playwright; Chrome or Playwright's Chromium; ffmpeg.
Voice: https://github.com/rhasspy/piper/releases/download/v0.0.2/voice-en-us-ryan-high.tar.gz

Brix (the 3D presenter) is switched off for now: videos show the wall with the text near the middle. Set DB_BRIX=1 to bring him back.
