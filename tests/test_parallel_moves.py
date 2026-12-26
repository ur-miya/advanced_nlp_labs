from concurrent.futures import ThreadPoolExecutor

import pytest

from lab1.scripts.make_fixtures import build
from shared.tools import move


@pytest.mark.parametrize("round_no", range(8))
def test_parallel_moves_into_new_folders(tmp_path, round_no):
    root = tmp_path / "ws"
    manifest = build(root, tmp_path / "session")
    jobs = []
    for entry in manifest["files"]:
        if entry["scope"] != "input":
            continue
        topic = entry["topic"]
        category = "unsorted" if topic is None else (topic if isinstance(topic, str) else topic[0])
        jobs.append((f"input/{entry['path']}", f"data/{category}/{entry['path'].replace('/', '_')}"))
    with ThreadPoolExecutor(15) as pool:
        results = list(pool.map(lambda job: (job, move(root, *job)), jobs))
    failures = [(job, r.error.code, r.error.message) for job, r in results if not r.ok]
    assert not failures, failures
