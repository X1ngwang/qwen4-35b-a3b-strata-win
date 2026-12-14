#!/usr/bin/env python3
"""Verify the layer-major cached-image patch against a running Strata server.

Why this exists: after the patch, an image that lives only in the *cached prefix*
must no longer turn layer-major off.  The test is two requests:

  A) one small image + a short question      -> the image prompt (layer-major off is correct)
  B) the same history (image still in it) + a long pure-text tail
                                             -> image is now in the cached prefix,
                                                layer-major must stay ON

Then read the engine log for the verdict:

  grep -E "layer-major|prompt [0-9]+ tokens =" <engine log> | tail -12

Patched  : "layer-major (layers 0..40): N tokens in M super-chunk(s)"   ~1900 tok/s @5.6K
Unpatched: no layer-major line for that request,                          ~580 tok/s
           and the last layer-major line is "off ... an image prompt"

Usage:
  python tools/verify-layer-major.py                       # log hint only
  python tools/verify-layer-major.py --log E:/stratra/logs/engine-mid.log
"""
import argparse
import base64
import json
import struct
import sys
import time
import urllib.request
import zlib


def make_png(width, height, rgb=(200, 60, 40)):
    """A small PNG: a solid box on a light background (the vision encoder sees two colors)."""
    raw = bytearray()
    for y in range(height):
        raw.append(0)
        for x in range(width):
            if 0.25 * width < x < 0.75 * width and 0.25 * height < y < 0.75 * height:
                raw.extend(rgb)
            else:
                raw.extend((235, 235, 235))

    def chunk(tag, data):
        body = struct.pack(">I", len(data)) + tag + data
        return body + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + chunk(b"IEND", b""))


def pick_model(base):
    with urllib.request.urlopen(base + "/models", timeout=30) as r:
        data = json.loads(r.read().decode())
    items = data.get("data") or []
    if not items:
        sys.exit("no model loaded on " + base)
    return items[0]["id"]


def chat(base, model, messages, max_tokens, tag):
    body = json.dumps({"model": model, "messages": messages, "max_tokens": max_tokens,
                       "temperature": 0, "stream": False}).encode()
    req = urllib.request.Request(base + "/chat/completions", data=body,
                                 headers={"Content-Type": "application/json"})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=1800) as r:
        out = json.loads(r.read().decode())
    dt = time.time() - t0
    usage = out.get("usage") or {}
    timings = out.get("timings") or {}
    msg = (out.get("choices") or [{}])[0].get("message") or {}
    # a reasoning model keeps the answer in reasoning_content until it finishes thinking
    answer = (msg.get("content") or "").strip()
    print("[%s] %.1fs  prompt=%s  completion=%s  prefill=%s tok/s  decode=%s tok/s"
          % (tag, dt, usage.get("prompt_tokens"), usage.get("completion_tokens"),
             round(timings.get("prompt_per_second", 0), 1),
             round(timings.get("predicted_per_second", 0), 1)))
    if answer:
        print("      answer: %r" % answer[:120])
    return answer


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:18086/v1", help="OpenAI-compatible base URL")
    ap.add_argument("--model", default="", help="model id (default: the first one the server lists)")
    ap.add_argument("--tail-chars", type=int, default=6000, help="length of the pure-text tail")
    ap.add_argument("--log", default="", help="engine log to grep for the verdict")
    a = ap.parse_args()

    base = a.url.rstrip("/")
    model = a.model or pick_model(base)
    print("server %s  model %s\n" % (base, model))

    img = base64.b64encode(make_png(283, 57)).decode()
    history = [{"role": "user", "content": [
        {"type": "text", "text": "这张图上有什么颜色？只回答一个词。"},
        {"type": "image_url", "image_url": {"url": "data:image/png;base64," + img}},
    ]}]
    answer = chat(base, model, history, 600, "A image prompt")

    para = ("岩层在压力下缓慢变形，工程师用基准测试记录每一次预填充的吞吐。"
            "The prefill path streams experts from disk while the CPU helps with the "
            "attention math, so a long prompt is measured by tokens per second. ")
    tail = (para * (a.tail_chars // len(para) + 1))[:a.tail_chars]
    history2 = history + [{"role": "assistant", "content": answer or "红色"},
                          {"role": "user", "content": "接着上面的图，读完这段材料并复述要点：\n" + tail}]
    chat(base, model, history2, 64, "B same history + long text tail")

    print("\nverdict: layer-major must be ON for B, OFF for A.")
    if a.log:
        import os
        if not os.path.isfile(a.log):
            sys.exit("log not found: " + a.log)
        print("\n--- last layer-major / prompt lines ---")
        lines = []
        with open(a.log, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                if "layer-major" in line or "prompt " in line and " tokens =" in line:
                    lines.append(line.rstrip())
        for line in lines[-12:]:
            print("  " + line[:200])
    else:
        print("  now grep the engine log:")
        print('    grep -E "layer-major|prompt [0-9]+ tokens =" <engine log> | tail -12')
    return 0


if __name__ == "__main__":
    sys.exit(main())
