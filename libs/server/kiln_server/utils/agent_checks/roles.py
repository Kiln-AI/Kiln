from collections.abc import Mapping
from enum import StrEnum

from kiln_server.access.roles import ROLES

ROLES_KEY = "x-kiln-roles"


class EvalData(StrEnum):
    ROWS = "rows"
    ITEM = "item"
    ITEMS = "items"
    EXCLUDE = "exclude"
    BULK = "bulk"
    NUMBERS = "numbers"
    RAG = "rag"
    MEMORY = "memory"


def roles(
    agent_policy: dict, *groups: frozenset[str], eval_data: EvalData | None = None
) -> dict:
    """Declare which scoped connections can call an operation and its eval-data rule."""
    if "x-agent-policy" not in agent_policy:
        raise ValueError("A route needs an agent policy")
    if not groups or (len(groups) > 1 and any(not group for group in groups)):
        raise ValueError("Declare at least one role group, or NO_MCP alone")
    names = frozenset.union(*groups)
    if unknown := names.difference(ROLES):
        raise ValueError(f"Unknown route roles: {sorted(unknown)}")
    declaration: dict = {"roles": sorted(names)}
    if eval_data is not None:
        declaration["eval_data"] = eval_data.value
    return {**agent_policy, ROLES_KEY: declaration}


def route_roles(openapi_extra: Mapping | None) -> frozenset[str] | None:
    if openapi_extra is None or ROLES_KEY not in openapi_extra:
        return None
    return frozenset(openapi_extra[ROLES_KEY]["roles"])


def route_eval_data(openapi_extra: Mapping | None) -> EvalData | None:
    if openapi_extra and (mark := openapi_extra.get(ROLES_KEY, {}).get("eval_data")):
        return EvalData(mark)
    return None
