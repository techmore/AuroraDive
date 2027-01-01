"""Measure local HTTP response audio, without playing or saving speech."""
import http.client
import json
import time

for trial in range(2):
    conn = http.client.HTTPConnection("127.0.0.1", 18765, timeout=60)
    body = json.dumps(dict(input="I see Chatgpt, konsole, systemsettings.", voice="ryan",
                           language="English", response_format="pcm", seed=42))
    start = time.perf_counter()
    conn.request("POST", "/v1/audio/speech", body, {"Content-Type": "application/json"})
    response = conn.getresponse()
    if response.status != 200:
        raise SystemExit(response.status)
    first = response.read(4096)
    delay = time.perf_counter() - start
    size = len(first) + len(response.read())
    print(f"Run {trial+1}: first 4096 bytes {delay:.3f}s, total {time.perf_counter()-start:.3f}s,"
          f" audio {size/48000:.3f}s", flush=True)
    conn.close()
