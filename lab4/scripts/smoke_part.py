import argparse
import json

from lab4.topics_agent import PART_BUDGET, TOPICS_ROOT, open_topics_runtime, run_job, validate_part, load_cards
from lab4.topics_core import TopicStore, build_part_request, freeze_corpus, parse_part_answer


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--part", type=int, default=0)
    ap.add_argument("--run-key", default="smoke")
    a = ap.parse_args()
    rt = open_topics_runtime("trace_smoke")
    try:
        store = TopicStore(TOPICS_ROOT)
        scope = store.freeze(a.run_key, "smoke", lambda: freeze_corpus(rt.es))
        ids = scope["parts"][a.part]
        request = build_part_request(scope, a.part, load_cards(rt, ids))
        res = run_job(rt, store, a.run_key, a.part, request, PART_BUDGET, validate_part(ids))
        print("task_id:", res["task_id"], "status:", res["status"], res["status_reason"])
        print("usage:", json.dumps(res["usage"]))
        print("problem:", res["problem"])
        print("answer:", res["answer"][:1500])
        print("parsed:", json.dumps(parse_part_answer(res["answer"], ids), ensure_ascii=False)[:1500])
        print("evidence:", json.dumps(res["evidence"][:3], ensure_ascii=False, indent=1))
        return 0
    finally:
        rt.close()


if __name__ == "__main__":
    raise SystemExit(main())