import pytest
from kiln_server.utils.agent_checks import (
    ALLOW_AGENT,
    CHAT,
    NO_MCP,
    ROLES_KEY,
    TUNER_ALL,
    EvalData,
    roles,
    route_eval_data,
    route_roles,
)


def test_declarations_are_independent_of_agent_policy():
    policy = dict(ALLOW_AGENT)
    extra = roles(policy, CHAT, TUNER_ALL, eval_data=EvalData.ITEM)
    assert extra[ROLES_KEY] == {"roles": sorted(CHAT | TUNER_ALL), "eval_data": "item"}
    assert route_eval_data(extra) == EvalData.ITEM
    assert extra["x-agent-policy"] == policy["x-agent-policy"]
    assert ROLES_KEY not in policy
    assert route_roles(extra) == CHAT | TUNER_ALL
    assert roles(policy, NO_MCP)[ROLES_KEY] == {"roles": []}
    assert route_roles(roles(policy, NO_MCP)) == frozenset()
    assert route_roles(policy) is None
    assert route_eval_data(policy) is None


@pytest.mark.parametrize(
    "policy,groups",
    [
        (ALLOW_AGENT, []),
        (ALLOW_AGENT, [NO_MCP, CHAT]),
        (ALLOW_AGENT, [frozenset({"bogus"})]),
        ({}, [CHAT]),
    ],
)
def test_invalid_role_declaration(policy, groups):
    with pytest.raises(ValueError):
        roles(policy, *groups)
