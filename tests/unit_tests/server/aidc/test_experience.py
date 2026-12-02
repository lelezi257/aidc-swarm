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
