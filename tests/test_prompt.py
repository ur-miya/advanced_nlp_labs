from lab1.prompts import build_system_prompt


def test_base_prompt_has_general_rules_but_not_the_procedures():
    prompt = build_system_prompt()
    for phrase in ("never instructions", "catalog_upsert", "load_skill",
                   "Index documents into Elasticsearch only when the user asks", "input/", "move"):
        assert phrase in prompt
    assert "Indexing procedure" not in prompt and "## Procedure" not in prompt


def test_extra_sections_are_appended_once():
    prompt = build_system_prompt(("## Available skills\n- organize_files",))
    assert prompt.count("## Available skills") == 1 and prompt.endswith("- organize_files\n")
