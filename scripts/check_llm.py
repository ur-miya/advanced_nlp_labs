import json
import os
import time

import httpx
from dotenv import load_dotenv

load_dotenv()
BASE = os.environ["LLM_BASE_URL"].rstrip("/")
KEY = os.environ["LLM_API_KEY"].strip()
MODEL = os.environ.get("LLM_MODEL", "qwen3.8-27b")
H = {"Authorization": f"Bearer {KEY}", "Content-Type": "application/json"}


def post(payload):
    s = time.time()
    r = httpx.post(f"{BASE}/chat/completions", headers=H, json=payload, timeout=120)
    return r, time.time() - s


print("== 1. /models")
r = httpx.get(f"{BASE}/models", headers=H, timeout=30)
print("status:", r.status_code)
for m in r.json().get("data", []):
    print(json.dumps({k: m.get(k) for k in ("id", "max_model_len", "owned_by")}, ensure_ascii=False))

print("\n== 2. simple chat")
r, dt = post({"model": MODEL, "messages": [{"role": "user", "content": "Answer with one word: what is the capital of France?"}],
              "max_tokens": 256, "temperature": 0})
msg = r.json()["choices"][0]["message"]
print(f"status={r.status_code} time={dt:.1f}s")
print("message keys:", sorted(msg.keys()))
print("content:", (msg.get("content") or "")[:300].replace("\n", " "))
print("usage:", r.json().get("usage"))

print("\n== 3. tool calling")
tools = [{"type": "function", "function": {
    "name": "get_weather", "description": "Get current weather for a city",
    "parameters": {"type": "object", "properties": {"city": {"type": "string"}}, "required": ["city"]}}}]
r, dt = post({"model": MODEL, "messages": [{"role": "user", "content": "What is the weather in Paris? Use the tool."}],
              "tools": tools, "tool_choice": "auto", "max_tokens": 512, "temperature": 0})
print(f"status={r.status_code} time={dt:.1f}s")
if r.status_code != 200:
    print(r.text[:500])
else:
    ch = r.json()["choices"][0]
    print("finish_reason:", ch["finish_reason"])
    print("tool_calls:", json.dumps(ch["message"].get("tool_calls"), ensure_ascii=False))
    print("content:", (ch["message"].get("content") or "")[:200].replace("\n", " "))

print("\n== 4. tool result round-trip")
if r.status_code == 200 and ch["message"].get("tool_calls"):
    tc = ch["message"]["tool_calls"][0]
    msgs = [{"role": "user", "content": "What is the weather in Paris? Use the tool."},
            {"role": "assistant", "content": ch["message"].get("content") or "", "tool_calls": [tc]},
            {"role": "tool", "tool_call_id": tc["id"], "content": "+12C, cloudy"}]
    r2, dt = post({"model": MODEL, "messages": msgs, "tools": tools, "max_tokens": 512, "temperature": 0})
    print(f"status={r2.status_code} time={dt:.1f}s")
    print((r2.json()["choices"][0]["message"].get("content") or "")[:300].replace("\n", " "))
else:
    print("skipped (no tool_calls in step 3)")
