import json
from pathlib import Path

import pytest

from lab1.agent import build_agent
from lab1.scripts.make_fixtures import build
from lab1.session import run_turn
from shared.config import get_settings
from shared.skills import SkillError, build_skill_tools, discover_skills, parse_skill, skills_prompt_section
from shared.tools.catalog_tool import build_all_tools
from shared.tracing import TraceWriter
from tests.fakes import ScriptedChatModel, ai, ai_tools

SKILLS_DIR = Path(__file__).resolve().parents[1] / "lab1" / "skills"


def test_repository_skills_are_valid():
    skills = discover_skills(SKILLS_DIR)
    assert [s.name for s in skills] == ["index_excerpts", "organize_files"]
    for skill in skills:
        assert 40 <= len(skill.description) <= 600
        assert len(skill.body) > 500 and "procedure" in skill.body.lower()


def test_prompt_section_lists_metadata_only():
    section = skills_prompt_section(discover_skills(SKILLS_DIR))
    assert "`organize_files`" in section and "`index_excerpts`" in section
    assert "## Procedure" not in section and "Indexing procedure" not in section and len(section) < 1500


@pytest.mark.parametrize("text,fragment", [
    ("no frontmatter\n", "must start with"),
    ("---\nname: demo\ndescription: x\n", "not closed"),
    ("---\nname: demo\n---\nbody\n", "description is required"),
    ("---\nname: other\ndescription: d\n---\nbody\n", "must match the folder name"),
    ("---\nname: Demo\ndescription: d\n---\nbody\n", "lowercase identifier"),
    ("---\nname: demo\ndescription: d\n---\n\n", "no instructions"),
    ("---\nname: [unclosed\n---\nbody\n", "invalid frontmatter"),
])
def test_invalid_skill_files_are_rejected(tmp_path, text, fragment):
    folder = tmp_path / "demo"
    folder.mkdir()
    (folder / "SKILL.md").write_text(text, encoding="utf-8")
    with pytest.raises(SkillError) as exc:
        parse_skill(folder / "SKILL.md")
    assert fragment in str(exc.value)


def test_load_skill_tool():
    tool = build_skill_tools(discover_skills(SKILLS_DIR))[0]
    assert tool.name == "load_skill" and "organize_files" in tool.description
    ok = json.loads(tool.invoke({"name": "organize_files"}))
    assert ok["ok"] and ok["data"]["instructions"].startswith("# organize_files")
    unknown = json.loads(tool.invoke({"name": "cook_dinner"}))
    assert unknown["error"]["code"] == "unknown_skill" and "index_excerpts" in unknown["error"]["message"]
    assert json.loads(tool.invoke({}))["error"]["code"] == "invalid_argument"


def test_agent_loads_a_skill_only_on_demand(tmp_path):
    root = tmp_path / "workspace"
    build(root, tmp_path / "session")
    skills = discover_skills(SKILLS_DIR)
    llm = ScriptedChatModel(script=[ai_tools(("load_skill", {"name": "organize_files"})), ai("loaded"), ai("no skill needed")])
    agent = build_agent(get_settings(), root, llm=llm, tools=build_all_tools(root) + build_skill_tools(skills),
                        extra_sections=[skills_prompt_section(skills)])
    trace_path = tmp_path / "trace.jsonl"
    tracer = TraceWriter(trace_path, "skills")

    def turn(text):
        return run_turn(agent, text, thread_id="t", tracer=tracer, recursion_limit=25)

    assert turn("organize the input folder").answer == "loaded"
    assert turn("what is in the cooking folder?").answer == "no skill needed"

    system_prompt = llm.calls[0][0].content
    assert "`organize_files`" in system_prompt and "`index_excerpts`" in system_prompt
    assert "## Procedure" not in system_prompt and "Indexing procedure" not in system_prompt
    tool_message = next(m for m in llm.calls[1] if m.type == "tool")
    assert json.loads(tool_message.content)["data"]["instructions"].startswith("# organize_files")
    events = [json.loads(line) for line in trace_path.read_text(encoding="utf-8").splitlines()]
    loads = [e for e in events if e["type"] == "tool_call" and e["name"] == "load_skill"]
    assert [e["args"] for e in loads] == [{"name": "organize_files"}]
