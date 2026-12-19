"""One-off check for Milestone 9b-2: does the local Ollama model accept images, how well
does it read a slide picture, and how long does one picture take on this machine?

Run from backend/:  .venv/bin/python scripts/probe_vision.py [model]
Needs Ollama running locally. Draws a small fictional slide picture (no real data),
sends it once, and prints the description, what it got right, and the timing.
"""

import base64
import io
import json
import sys
import time
import urllib.request

from PIL import Image, ImageDraw, ImageFont

MODEL = sys.argv[1] if len(sys.argv) > 1 else "qwen3.5:9b"
EXPECTED = ["Lane bookings", "18", "25", "31", "Ana Ruiz"]


def picture() -> bytes:
    img = Image.new("RGB", (960, 540), "white")
    d = ImageDraw.Draw(img)
    big, small = ImageFont.load_default(size=40), ImageFont.load_default(size=28)
    d.text((40, 30), "Lane bookings per day", fill="black", font=big)
    for i, (day, value) in enumerate([("Mon", 18), ("Tue", 25), ("Wed", 31)]):
        x, h = 140 + i * 240, value * 10
        d.rectangle([x, 460 - h, x + 120, 460], fill=(40, 90, 160))
        d.text((x + 30, 470), day, fill="black", font=small)
        d.text((x + 35, 460 - h - 40), str(value), fill="black", font=small)
    d.text((620, 90), "Coach: Ana Ruiz", fill="black", font=small)
    out = io.BytesIO()
    img.save(out, format="PNG")
    return out.getvalue()


body = {
    "model": MODEL,
    "stream": False,
    "think": False,
    "options": {"num_predict": 300, "temperature": 0},
    "messages": [
        {
            "role": "user",
            "content": "Describe this slide picture for a search index. Write out every "
            "piece of text and every number you can read, exactly. Do not guess.",
            "images": [base64.b64encode(picture()).decode()],
        }
    ],
}
req = urllib.request.Request(
    "http://127.0.0.1:11434/api/chat",
    data=json.dumps(body).encode(),
    headers={"Content-Type": "application/json"},
)
start = time.monotonic()
try:
    with urllib.request.urlopen(req, timeout=600) as resp:
        reply = json.load(resp)
except urllib.error.HTTPError as exc:
    print("Ollama refused the request:", exc.code, exc.read().decode()[:500])
    sys.exit(1)
seconds = time.monotonic() - start
text = reply.get("message", {}).get("content", "")
print(f"Model: {MODEL}\nSeconds: {seconds:.1f}\nPrompt tokens: {reply.get('prompt_eval_count')}")
print(f"Output tokens: {reply.get('eval_count')}\n--- description ---\n{text}\n---")
found = [e for e in EXPECTED if e.lower() in text.lower()]
print(f"Read correctly: {len(found)}/{len(EXPECTED)} {found}")
