from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType


@dataclass(frozen=True)
class Role:
    name: str
    withheld_item_splits: frozenset[str] = frozenset()
    withheld_number_splits: frozenset[str] = frozenset()
    hidden_memory_tags: frozenset[str] = frozenset()
    unwritable_memory_tags: frozenset[str] = frozenset()
    protect_subject_evidence: bool = False
    attribute_probe_jobs: bool = False


NO_ROLE = Role("")
_HELD_OUT = frozenset({"val", "test"})
_TEST = frozenset({"test"})
DEFAULT_MCP_ROLE = Role("chat", _HELD_OUT, _TEST)
_TRAIN_ROLE_NAMES = ("tuner_build", "tuner_plan", "tuner_review")
ROLES: Mapping[str, Role] = MappingProxyType(
    {
        role.name: role
        for role in (
            DEFAULT_MCP_ROLE,
            Role("open"),
            Role("tuner_val", _HELD_OUT, _TEST, protect_subject_evidence=True),
            *(
                Role(
                    name,
                    _HELD_OUT,
                    _HELD_OUT,
                    frozenset({"val"}),
                    frozenset({"val", "baseline", "owner_question"}),
                    protect_subject_evidence=True,
                    attribute_probe_jobs=name == "tuner_build",
                )
                for name in _TRAIN_ROLE_NAMES
            ),
        )
    }
)

NO_MCP: frozenset[str] = frozenset()
CHAT = frozenset({DEFAULT_MCP_ROLE.name, "open"})
TUNER_BUILD = frozenset({"tuner_build"})
TUNER_PLAN = frozenset({"tuner_plan"})
TUNER_REVIEW = frozenset({"tuner_review"})
TUNER_VAL = frozenset({"tuner_val"})
TUNER_TRAIN = frozenset(_TRAIN_ROLE_NAMES)
TUNER_ALL = TUNER_TRAIN | TUNER_VAL
