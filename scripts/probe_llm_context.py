import os
import re
import time

import httpx
from dotenv import load_dotenv

load_dotenv()
BASE = os.environ["LLM_BASE_URL"].rstrip("/")
H = {"Authorization": f"Bearer {os.environ['LLM_API_KEY'].strip()}", "Content-Type": "application/json"}
MODEL = os.environ.get("LLM_MODEL", "qwen3.8-27b")


def ask(n_words, extra=None):
    text = "alpha " * n_words + "\nAnswer with one word: ok."
    payload = {"model": MODEL, "messages": [{"role": "user", "content": text}],
               "max_tokens": 64, "temperature": 0}
    if extra:
        payload.update(extra)
    s = time.time()
    r = httpx.post(f"{BASE}/chat/completions", headers=H, json=payload, timeout=600)
    return r, time.time() - s


print("== context ladder (prompt_tokens reported by server)")
for n in (2_000, 8_000, 16_000, 32_000, 64_000, 100_000, 130_000, 200_000, 300_000):
    r, dt = ask(n)
    if r.status_code == 200:
        print(f"words={n:>7} ok  prompt_tokens={r.json()['usage']['prompt_tokens']:>7}  {dt:5.1f}s")
    else:
        msg = r.text[:600].replace("\n", " ")
        print(f"words={n:>7} HTTP {r.status_code}  {msg}")
        m = re.search(r"maximum (?:context )?length (?:is )?(\d+)", msg)
        if m:
            print("=> parsed max context:", m.group(1))
        break

print("\n== thinking on/off (completion_tokens)")
for label, extra in (("default", None),
                     ("enable_thinking=false", {"chat_template_kwargs": {"enable_thinking": False}})):
    r, dt = ask(10, extra)
    if r.status_code == 200:
        j = r.json()
        m = j["choices"][0]["message"]
        print(f"{label:<24} completion_tokens={j['usage']['completion_tokens']:>4} "
              f"reasoning={'yes' if m.get('reasoning_content') else 'no'} content={(m.get('content') or '').strip()[:30]!r}")
    else:
        print(label, "HTTP", r.status_code, r.text[:200])
