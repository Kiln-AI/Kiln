"""A candidate never loses a run-config property of its parent only because
the tuner does not know it (`rc_inherit`, through the gateway's
`create_run_config`). Every id is invented."""

from __future__ import annotations

import pytest

from kiln_harness_tuner.rc_inherit import (
    FROZEN_KEYS,
    InheritError,
    check_fork,
    check_frozen,
    inherit,
)
from kiln_harness_tuner.schemas import ProbeCheck

RC_PROP_KEYS = (
    "type",
    "model_name",
    "model_provider_name",
    "thinking_level",
    "prompt_id",
    "structured_output_mode",
    "temperature",
    "top_p",
    "tools_config",
    "skills_config",
    "input_transform",
)

PARENT_ID = "424242000101"
NEW_ID = "424242000102"


def _props(provider: str = "fireworks_ai", **extra) -> dict:
    return {
        "type": "kiln_agent",
        "model_provider_name": provider,
        "model_name": "llama_x",
        "prompt_id": "id::424242000103",
        "structured_output_mode": "json_schema",
        **extra,
    }


ZDR = {"openrouter_routing": {"zero_data_retention": True}}


# ---- the rule ----


def test_an_unknown_property_of_the_parent_is_carried():
    parent = _props(future_knob={"a": 1})
    child, carried = inherit(parent, _props(), RC_PROP_KEYS)
    assert child["future_knob"] == {"a": 1}
    assert carried == ["future_knob"]
    child["future_knob"]["a"] = 2  # a copy, not the parent's own value
    assert parent["future_knob"] == {"a": 1}


def test_a_property_the_candidate_names_is_its_own():
    child, carried = inherit(_props(future_knob=1), _props(future_knob=2), RC_PROP_KEYS)
    assert child["future_knob"] == 2 and carried == []


def test_a_managed_property_left_out_stays_out():
    parent = _props(tools_config={"tools": ["kiln_tool::code::424242000104"]})
    child, carried = inherit(parent, _props(), RC_PROP_KEYS)
    assert "tools_config" not in child and carried == []


@pytest.mark.parametrize("key", [k for k in FROZEN_KEYS if k != "openrouter_routing"])
def test_a_frozen_property_is_carried_and_cannot_change(key):
    child, carried = inherit(_props(**{key: 7}), _props(), RC_PROP_KEYS)
    assert child[key] == 7 and carried == [key]
    with pytest.raises(InheritError, match="not a lever"):
        inherit(_props(**{key: 7}), _props(**{key: 8}), RC_PROP_KEYS)
    with pytest.raises(InheritError, match="not a lever"):
        inherit(_props(), _props(**{key: 8}), RC_PROP_KEYS)


def test_a_child_on_openrouter_keeps_zero_data_retention():
    parent = _props("openrouter", **ZDR)
    child, carried = inherit(parent, _props("openrouter"), RC_PROP_KEYS)
    assert child["openrouter_routing"] == {"zero_data_retention": True}
    assert carried == ["openrouter_routing"]
    for dropped in ({}, {"zero_data_retention": False}, None):
        with pytest.raises(InheritError, match="must keep it"):
            inherit(
                parent,
                _props("openrouter", openrouter_routing=dropped),
                RC_PROP_KEYS,
            )


def test_zero_data_retention_may_be_added_and_nothing_else_changes():
    parent = _props("openrouter", openrouter_routing={"sort": "price"})
    stricter = {"sort": "price", "zero_data_retention": True}
    child, _ = inherit(
        parent, _props("openrouter", openrouter_routing=stricter), RC_PROP_KEYS
    )
    assert child["openrouter_routing"] == stricter
    inherit(_props("openrouter"), _props("openrouter", **ZDR), RC_PROP_KEYS)
    with pytest.raises(InheritError, match="not a lever"):
        inherit(
            parent,
            _props("openrouter", openrouter_routing={"sort": "latency"}),
            RC_PROP_KEYS,
        )


def test_the_routing_does_not_follow_a_child_off_openrouter():
    child, carried = inherit(_props("openrouter", **ZDR), _props(), RC_PROP_KEYS)
    assert "openrouter_routing" not in child and carried == []
    # Named by a child that copied the view and changed the provider: removed.
    child, _ = inherit(_props("openrouter", **ZDR), _props(**ZDR), RC_PROP_KEYS)
    assert "openrouter_routing" not in child


def test_stored_candidate_on_another_model_can_unset_seed_but_keeps_openrouter_retention():
    parent = _props("openrouter", seed=3, **ZDR)
    child = _props("openrouter", model_name="other_model")
    with pytest.raises(InheritError, match="zero data retention"):
        check_frozen(parent, child)
    check_frozen(parent, {**child, **ZDR})


def test_a_frozen_property_may_be_unset_on_another_model():
    parent = _props(max_output_tokens=32000)
    other = {**_props(), "model_name": "small_model", "max_output_tokens": None}
    child, carried = inherit(parent, other, RC_PROP_KEYS)
    assert child["max_output_tokens"] is None and carried == []
    with pytest.raises(InheritError, match="not a lever"):
        inherit(parent, _props(max_output_tokens=None), RC_PROP_KEYS)
    # Not set on either side: `null` and absent are the same.
    inherit(_props(), _props(seed=None), RC_PROP_KEYS)


def test_a_screen_fork_runs_the_same_checks():
    parent = _props("openrouter", **ZDR, seed=3)
    assert "not a lever" in (check_fork(parent, {**parent, "seed": 4}) or "")
    assert "must keep it" in (
        check_fork(parent, {**parent, "openrouter_routing": {}}) or ""
    )
    moved = {**parent, "model_provider_name": "fireworks_ai"}
    assert check_fork(parent, moved) is None
    assert "openrouter_routing" not in moved  # removed off OpenRouter
    assert check_fork(parent, dict(parent)) is None


def test_a_probe_may_not_override_a_frozen_property():
    with pytest.raises(ValueError, match="not levers"):
        ProbeCheck(count="tool_calls", overrides={"seed": 1})


def test_a_parent_without_the_properties_changes_nothing():
    # A server that does not return a property gives nothing to carry.
    request = _props(temperature=0.2)
    child, carried = inherit(_props(), request, RC_PROP_KEYS)
    assert child == request and carried == []
