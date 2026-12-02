from jiuwenswarm.server.aidc.experience import ExperienceLibrary
import pytest


def test_visible_versions_are_immutable_and_assemble_in_native_format(tmp_path):
    library = ExperienceLibrary(tmp_path)
    skill = library.publish("west","skill","queue-check","queue delay","case1","Check queue depth first.")
    memory = library.publish("west","memory","queue-check","last incident","case1","Check current observations.")
    revised = library.publish("west","skill","queue-check","queue delay","case1","Check two sources.")
    assert revised != skill
    assert "Check queue depth first" in (library.catalog.skill(skill).directory/"SKILL.md").read_text()
    assert "case1" in library.catalog.knowledge(memory).path.read_text()
    assert library.select("west",[revised,memory]) == {"skills":(revised,),"knowledge":(memory,)}
    with pytest.raises(ValueError):
        library.select("east",[skill])


def test_preview_and_compare_match_the_original_native_files(tmp_path):
    library = ExperienceLibrary(tmp_path)
    first = library.publish("west","skill","check","first","incident-1","Read A.")
    second = library.publish("west","skill","check","second","incident-2","Read B.")
    memory = library.publish("west","memory","check","note","incident-1","Past observation.")
    view = library.document("west",second,first)
    assert view["document"] == (library.catalog.skill(second).directory/"SKILL.md").read_text()
    assert "-Read A." in view["changes"] and "+Read B." in view["changes"]
    with pytest.raises(KeyError):
        library.document("east",second)
    with pytest.raises(ValueError):
        library.document("west",second,memory)


def test_trace_matches_the_native_read_argument_and_actual_copy():
    from types import SimpleNamespace
    snapshot=SimpleNamespace(knowledge_root="resources/knowledge/release",
                             load_spec=lambda: SimpleNamespace(skills=["steps"]))
    docs={"steps":"skill","old-steps":"skill","lesson.md":"memory"}
    refs=ExperienceLibrary.references
    assert refs("skill_tool",'{"skill_name":"steps"}',docs,snapshot)==["steps"]
    assert refs("skill_tool",'{"skill_name":"old-steps"}',docs,snapshot)==[]
    assert refs("read_file",'{"file_path":"resources/knowledge/release/lesson.md"}',docs,snapshot)==["lesson.md"]
    assert refs("read_file",'{"file_path":"draft/lesson.md"}',docs,snapshot)==[]
    assert refs("search",'{"query":"lesson.md"}',docs,snapshot)==[]
    assert refs("skill_tool",'{"skill_name":["steps"]}',docs,snapshot)==[]
