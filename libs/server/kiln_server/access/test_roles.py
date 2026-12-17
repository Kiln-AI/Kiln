import pytest

from kiln_server.access.roles import DEFAULT_MCP_ROLE, NO_ROLE, ROLES


def test_role_definitions():
    held = {"val", "test"}
    for name in ["tuner_build", "tuner_plan", "tuner_review"]:
        role = ROLES[name]
        assert role.withheld_item_splits == role.withheld_number_splits == held
        assert role.hidden_memory_tags == {"val"}
        assert role.unwritable_memory_tags == {"val", "baseline", "owner_question"}
    for name in ["chat", "tuner_val"]:
        role = ROLES[name]
        assert role.withheld_item_splits == held
        assert role.withheld_number_splits == {"test"}
        assert not role.hidden_memory_tags and not role.unwritable_memory_tags
    for role in [ROLES["open"], NO_ROLE]:
        assert not (
            role.hidden_memory_tags
            or role.unwritable_memory_tags
            or role.withheld_item_splits
            or role.withheld_number_splits
        )
    assert DEFAULT_MCP_ROLE is ROLES["chat"]
    assert NO_ROLE.name not in ROLES
    with pytest.raises(TypeError):
        ROLES["another"] = ROLES["open"]
