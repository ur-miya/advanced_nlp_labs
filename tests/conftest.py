import os

import pytest

GATES = {"llm": "RUN_LLM_TESTS", "es": "RUN_ES_TESTS"}


def pytest_collection_modifyitems(config, items):
    for item in items:
        for marker, env_var in GATES.items():
            if marker in item.keywords and os.getenv(env_var) != "1":
                item.add_marker(pytest.mark.skip(reason=f"set {env_var}=1 to run"))
