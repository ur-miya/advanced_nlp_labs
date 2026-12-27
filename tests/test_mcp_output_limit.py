from lab2.scripts.demo_mcp_output import run_checks


def test_an_mcp_tool_result_goes_through_the_output_limiter():
    failed = [(name, detail) for name, ok, detail in run_checks() if not ok]
    assert failed == []
