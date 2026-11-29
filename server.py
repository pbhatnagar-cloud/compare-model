#!/usr/bin/env python3
"""Compare Model: local web app to browse top Hugging Face models and test them on OpenRouter.

Run:  python3 server.py   then open http://127.0.0.1:8787
Uses only the standard library. The OpenRouter key is read from .env and never sent to the browser.
"""
import base64
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "static"
HOST = os.environ.get("HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", "8787"))
MAX_BODY = 30 * 1024 * 1024  # images and audio arrive base64-encoded
CACHE_TTL = 15 * 60

HF_TASKS = {
    "text": ["text-generation"],
    "any": ["any-to-any"],
    "imgtt": ["image-text-to-text"],
    "itt": ["image-to-text"],
    "i2i": ["image-to-image"],
    "t2i": ["text-to-image"],
    "t2v": ["text-to-video"],
    "tts": ["text-to-speech"],
    "voice": ["automatic-speech-recognition"],
}
JOB_ID_OK = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_")
HF_SORTS = {"downloads", "likes", "trendingScore"}


def load_env(path):
    env = {}
    if not path.exists():
        return env
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        v = v.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
            v = v[1:-1]
        env[k.strip()] = v
    return env


ENV = load_env(ROOT / ".env")
API_KEY = ENV.get("OPENROUTER_API_KEY") or os.environ.get("OPENROUTER_API_KEY", "")
BASE_URL = (ENV.get("OPENROUTER_BASE_URL") or "https://openrouter.ai/api/v1").rstrip("/")

_cache = {}


def fetch_json(url, headers=None, data=None, timeout=30):
    req = urllib.request.Request(url, data=data, headers=headers or {})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def cached(key, fn):
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < CACHE_TTL:
        return hit[1]
    val = fn()
    _cache[key] = (time.time(), val)
    return val


def or_headers():
    return {
        "Authorization": f"Bearer {API_KEY}",
        "Content-Type": "application/json",
        "HTTP-Referer": f"http://{HOST}:{PORT}",
        "X-Title": "Compare Model",
    }


def hf_top(category, sort):
    out, seen = [], set()
    for task in HF_TASKS[category]:
        q = urllib.parse.urlencode({"pipeline_tag": task, "sort": sort, "direction": -1, "limit": 30})
        for m in fetch_json(f"https://huggingface.co/api/models?{q}"):
            if m["id"] in seen:
                continue
            seen.add(m["id"])
            out.append({
                "id": m["id"],
                "task": task,
                "downloads": m.get("downloads", 0),
                "likes": m.get("likes", 0),
                "trendingScore": m.get("trendingScore", 0),
            })
    out.sort(key=lambda m: m.get(sort) or 0, reverse=True)
    return out[:30]


def inline_image_urls(payload):
    """Download http(s) image URLs and send them as data URLs; some sites block OpenRouter's providers."""
    lists = [msg.get("content") for msg in payload.get("messages", [])]
    lists += [payload.get("input_references"), payload.get("frame_images")]
    for parts in lists:
        if not isinstance(parts, list):
            continue
        for part in parts:
            img = part.get("image_url") if isinstance(part, dict) else None
            url = img.get("url", "") if isinstance(img, dict) else ""
            if not url.startswith(("http://", "https://")):
                continue
            req = urllib.request.Request(url, headers={"User-Agent": "CompareModel/1.0 (local test app)"})
            with urllib.request.urlopen(req, timeout=30) as r:
                data = r.read(MAX_BODY + 1)
                ctype = r.headers.get_content_type()
            if len(data) > MAX_BODY or not ctype.startswith("image/"):
                raise ValueError(f"image URL did not return an image under 30 MB: {url}")
            img["url"] = f"data:{ctype};base64,{base64.b64encode(data).decode()}"


def pcm_to_wav(pcm, rate=24000):
    """Wrap raw 16-bit mono PCM (OpenRouter's default speech format, 24 kHz) in a WAV header so browsers can play it."""
    import struct
    return (b"RIFF" + struct.pack("<I", 36 + len(pcm)) + b"WAVEfmt "
            + struct.pack("<IHHIIHH", 16, 1, 1, rate, rate * 2, 2, 16)
            + b"data" + struct.pack("<I", len(pcm)) + pcm)


def upstream_error(e):
    detail = e.read()[:2000].decode(errors="replace")
    try:
        detail = json.loads(detail).get("error", {}).get("message", detail)
    except Exception:
        pass
    return f"OpenRouter {e.code}: {detail}"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        sys.stderr.write("%s %s\n" % (self.command, self.path.split("?")[0]))

    def send_json(self, obj, status=200):
        body = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        url = urllib.parse.urlparse(self.path)
        qs = urllib.parse.parse_qs(url.query)
        try:
            if url.path == "/api/hf":
                cat = qs.get("category", ["text"])[0]
                sort = qs.get("sort", ["downloads"])[0]
                if cat not in HF_TASKS or sort not in HF_SORTS:
                    return self.send_json({"error": "bad category or sort"}, 400)
                return self.send_json(cached(f"hf:{cat}:{sort}", lambda: hf_top(cat, sort)))
            if url.path == "/api/models":
                return self.send_json(cached("or:models", lambda: fetch_json(f"{BASE_URL}/models?output_modalities=all")["data"]))
            # Video and speech models list their durations, resolutions, voices and formats on separate endpoints.
            if url.path == "/api/videomodels":
                return self.send_json(cached("or:video", lambda: fetch_json(f"{BASE_URL}/videos/models", or_headers())["data"]))
            if url.path == "/api/speechmodels":
                return self.send_json(cached("or:speech", lambda: fetch_json(f"{BASE_URL}/audio/speech/models", or_headers())["data"]))
            if not API_KEY and url.path.startswith(("/api/key", "/api/video/", "/api/generation")):
                return self.send_json({"error": "OPENROUTER_API_KEY missing from .env"}, 500)
            if url.path == "/api/key":
                return self.send_json(fetch_json(f"{BASE_URL}/key", or_headers()).get("data", {}))
            if url.path == "/api/generation":
                gid = qs.get("id", [""])[0]
                if not gid or not set(gid) <= JOB_ID_OK:
                    return self.send_json({"error": "bad id"}, 400)
                return self.send_json(fetch_json(f"{BASE_URL}/generation?id={gid}", or_headers()).get("data", {}))
            if url.path.startswith("/api/video/"):
                return self.video_get(url.path[len("/api/video/"):])
            return self.serve_static(url.path)
        except urllib.error.HTTPError as e:
            return self.send_json({"error": upstream_error(e)}, 502)
        except Exception as e:
            return self.send_json({"error": str(e)}, 502)

    def do_POST(self):
        # Speech-to-text, image, video and speech models each have their own endpoint, not chat/completions.
        upstream = {"/api/run": "chat/completions", "/api/transcribe": "audio/transcriptions",
                    "/api/images": "images", "/api/video": "videos", "/api/speech": "audio/speech"}.get(self.path)
        if not upstream:
            return self.send_json({"error": "not found"}, 404)
        if not API_KEY:
            return self.send_json({"error": "OPENROUTER_API_KEY missing from .env"}, 500)
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY:
            return self.send_json({"error": "request too large (30 MB max)"}, 413)
        try:
            payload = json.loads(self.rfile.read(length))
        except json.JSONDecodeError:
            return self.send_json({"error": "invalid JSON"}, 400)
        if upstream == "chat/completions":
            payload["usage"] = {"include": True}
            payload["stream"] = False
        try:
            inline_image_urls(payload)
        except urllib.error.HTTPError as e:
            return self.send_json({"error": f"Could not download the image URL (HTTP {e.code}). Try uploading the file instead."}, 400)
        except Exception as e:
            return self.send_json({"error": f"Could not download the image URL: {e}"}, 400)
        t0 = time.time()
        try:
            if upstream == "audio/speech":
                res = self.speech(payload)
            else:
                res = fetch_json(f"{BASE_URL}/{upstream}", or_headers(),
                                 json.dumps(payload).encode(), timeout=300)
        except urllib.error.HTTPError as e:
            return self.send_json({"error": upstream_error(e)}, 502)
        except Exception as e:
            return self.send_json({"error": str(e)}, 502)
        res["_latency_ms"] = round((time.time() - t0) * 1000)
        return self.send_json(res)

    def speech(self, payload):
        """Text-to-speech returns raw audio bytes; hand it to the browser as base64 JSON."""
        req = urllib.request.Request(f"{BASE_URL}/audio/speech", data=json.dumps(payload).encode(), headers=or_headers())
        with urllib.request.urlopen(req, timeout=300) as r:
            audio = r.read()
            ctype = r.headers.get_content_type()
            gen_id = r.headers.get("X-Generation-Id", "")
        if ctype == "application/json":  # output_delivery=url, or an error body with 200
            return json.loads(audio)
        if ctype in ("audio/pcm", "audio/l16", "application/octet-stream") or payload.get("response_format") == "pcm":
            audio, ctype = pcm_to_wav(audio), "audio/wav"
        return {"audio_b64": base64.b64encode(audio).decode(), "mime": ctype,
                "bytes": len(audio), "generation_id": gen_id}

    def video_get(self, rest):
        """Poll a video job (/api/video/<id>) or download its file (/api/video/<id>/content)."""
        job, _, tail = rest.partition("/")
        if not job or not set(job) <= JOB_ID_OK or tail not in ("", "content"):
            return self.send_json({"error": "bad video job id"}, 400)
        if not tail:
            return self.send_json(fetch_json(f"{BASE_URL}/videos/{job}", or_headers()))
        req = urllib.request.Request(f"{BASE_URL}/videos/{job}/content?index=0", headers=or_headers())
        with urllib.request.urlopen(req, timeout=300) as r:
            body, ctype = r.read(), r.headers.get_content_type()
        self.send_response(200)
        self.send_header("Content-Type", ctype or "video/mp4")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def serve_static(self, path):
        if path in ("", "/"):
            path = "/index.html"
        f = (STATIC / path.lstrip("/")).resolve()
        if STATIC not in f.parents or not f.is_file():
            return self.send_json({"error": "not found"}, 404)
        types = {".html": "text/html; charset=utf-8", ".js": "text/javascript", ".css": "text/css"}
        body = f.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", types.get(f.suffix, "application/octet-stream"))
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    if not API_KEY:
        print("Warning: OPENROUTER_API_KEY not found in .env; browsing works but tests will fail.")
    print(f"Compare Model running at http://{HOST}:{PORT}")
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
