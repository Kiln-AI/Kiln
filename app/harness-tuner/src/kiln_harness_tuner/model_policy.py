"""The model policy: which (provider, model) pairs a run config may use.

Some deployments may run the subject task only on some providers. Some
models may go through a router only when they are closed models, and some
providers are not allowed at all. That is a rule
about where the task's data is sent, so it is enforced in code at every place
a run config comes into being or is measured — never only in a prompt.

A policy is a JSON file passed with `--model-policy`:

```
{
  "description": "free text, shown to the planner",
  "allow":      [{"provider": "<glob>", "model": "<glob>"}, ...],
  "deny":       [{"provider": "<glob>", "model": "<glob>", "reason": "..."}],
  "exceptions": [{"provider": "<exact>", "model": "<exact>", "reason": "..."}],
  "restrictions": [{"name": "...", "statement": "...", "allow": [...],
                    "deny": [...], "otherwise": "..."}]
}
```

A pair is decided in this order, and the first step that matches decides:

0. **restrictions** — what the owner stated at the start (`restrictions.py`
   writes them: the providers, the model origin, the data retention). A pair
   must pass every restriction: none of its `deny` rules matches, and one of
   its `allow` rules does. A pair that fails one is refused, whatever the
   rules below say. An exception does not pass a restriction.
1. **exceptions** — an exact (provider, model) pair, no wildcards. Allowed,
   whatever the other rules say. This is how a one-off pair is let through
   that a general deny (or the absence of an allow) would refuse.
2. **deny** — any glob match refuses.
3. **allow** — any glob match allows.
4. Otherwise refused. A policy is an allowlist.

Globs are `fnmatch` patterns, case-sensitive, over the Kiln provider id
(`model_provider_name`) and the Kiln model id (`model_name`). No policy means
every pair is allowed — the behaviour before this module.

Without a policy, `--models` says which models the task may use
(`resolve_models`). `keep` becomes a policy too, at start-up, once the
baseline's pair is known (`keep_policy`): one exception, the baseline's
(provider, model), and nothing else. So "keep the model" is enforced by the
same checks as a policy file.

A sub-agent is subject to the policy. A run config that attaches a
`kiln_task::` tool sends the task's data to the model of the run config
that the tool pins, so that pair is checked with the run config's own: in
the gateway when a run config or a sub-agent is created, and in the loop
before a run config is measured or promoted.

Judges are not subject to the policy: an eval config names its model under
`model_provider`/`model_name` (not `model_provider_name`), evals are frozen,
and the policy is about the task under optimisation.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass, replace
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any

from kiln_harness_tuner.objective import is_efficiency

_WILDCARDS = set("*?[]")

# `--models`: keep = the baseline's (provider, model) only; any = every model
# Kiln offers. The default follows the objective (`resolve_models`).
MODEL_CHOICES = ("keep", "any")
# The most models the start-up model preflight tests; past it, a run's other
# allowed models go untested (`model_preflight`). The guided start's picker
# takes at most this many.
MAX_CHECKED_MODELS = 12
KEEP_SOURCE = "--models keep"
# The names of the restrictions about where the task's data goes, which
# also cover a judge (`ModelPolicy.route_refusal`).
ROUTE_RESTRICTIONS = ("providers", "data_retention")


def resolve_models(models: str | None, objective: str) -> str:
    """`--models` as the run uses it: the flag, else `keep` under the
    quality objective and `any` under speed and cost, where a model or
    provider swap is the first lever. A `--model-policy` replaces it."""
    if models is not None:
        return models
    return "any" if is_efficiency(objective) else "keep"


def keep_policy(
    provider: str, model: str, sub_agents: Iterable[tuple[str, str]] = ()
) -> dict[str, Any]:
    """The policy `--models keep` stands for, as JSON: the baseline's one
    pair, as an exception. Every other pair is refused. `sub_agents`: the
    pairs of the sub-agents that the baseline attaches. They are
    `sub_agent_exceptions`: a sub-agent may keep its model, and the subject
    may not move to it."""
    extra = [pair for pair in dict.fromkeys(sub_agents) if pair != (provider, model)]
    kept = "".join(f", and its sub-agents' {p}/{m}" for p, m in extra)
    data: dict[str, Any] = {
        "description": (
            f"Keep the task's model: {provider}/{model}{kept} ({KEEP_SOURCE})."
            " No other model or provider is allowed. Thinking level,"
            " temperature and top_p may change."
        ),
        "exceptions": [
            {"provider": provider, "model": model, "reason": "the baseline's model"}
        ],
    }
    if extra:
        data["sub_agent_exceptions"] = [
            {
                "provider": p,
                "model": m,
                "reason": "the model of a sub-agent of the baseline",
            }
            for p, m in extra
        ]
    return data


class ModelPolicyError(ValueError):
    """The policy file cannot be loaded. A start-up error with a fix line."""


@dataclass(frozen=True)
class Rule:
    provider: str
    model: str
    reason: str = ""

    def matches(self, provider: str, model: str) -> bool:
        return fnmatchcase(provider, self.provider) and fnmatchcase(model, self.model)

    def label(self) -> str:
        return f"{self.provider}/{self.model}"

    @property
    def exact(self) -> bool:
        """No wildcard: the rule names one provider and one model."""
        return not _WILDCARDS & set(self.provider + self.model)

    @property
    def exact_provider(self) -> bool:
        """No wildcard in the provider: the rule names one provider."""
        return not _WILDCARDS & set(self.provider)


@dataclass(frozen=True)
class Decision:
    allowed: bool
    why: str


@dataclass(frozen=True)
class Restriction:
    """One restriction the owner stated, as rules. A pair passes when no
    `deny` rule matches it and an `allow` rule does. `statement` is the
    restriction in words, for a refusal and for the planner. `otherwise` is
    why a pair that no rule matches is refused."""

    name: str
    statement: str
    allow: tuple[Rule, ...]
    deny: tuple[Rule, ...] = ()
    otherwise: str = ""

    def refusal(self, provider: str, model: str) -> str | None:
        """None when the pair passes, else why it does not."""
        for rule in self.deny:
            if rule.matches(provider, model):
                return rule.reason or f"denied by {rule.label()}"
        if any(rule.matches(provider, model) for rule in self.allow):
            return None
        return self.otherwise or "no rule of the restriction allows it"

    def to_json(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "statement": self.statement,
            "allow": [_rule_json(rule) for rule in self.allow],
            "deny": [_rule_json(rule) for rule in self.deny],
            "otherwise": self.otherwise,
        }


def _rule_json(rule: Rule) -> dict[str, str]:
    row = {"provider": rule.provider, "model": rule.model}
    if rule.reason:
        row["reason"] = rule.reason
    return row


@dataclass(frozen=True)
class ModelPolicy:
    allow: tuple[Rule, ...]
    deny: tuple[Rule, ...] = ()
    exceptions: tuple[Rule, ...] = ()
    description: str = ""
    restrictions: tuple[Restriction, ...] = ()
    # Exact pairs that a sub-agent may use and the subject may not.
    sub_agent_exceptions: tuple[Rule, ...] = ()

    def decide(
        self, provider: str | None, model: str | None, *, sub_agent: bool = False
    ) -> Decision:
        if not provider or not model:
            return Decision(
                False,
                "the run config names no model provider and model, so the"
                " policy cannot place it",
            )
        for restriction in self.restrictions:
            why = restriction.refusal(provider, model)
            if why is not None:
                return Decision(False, f"restriction '{restriction.statement}': {why}")
        extra = self.sub_agent_exceptions if sub_agent else ()
        for rule in (*self.exceptions, *extra):
            if rule.provider == provider and rule.model == model:
                return Decision(True, f"exception {rule.label()}")
        for rule in self.deny:
            if rule.matches(provider, model):
                reason = f" — {rule.reason}" if rule.reason else ""
                return Decision(False, f"denied by {rule.label()}{reason}")
        for rule in self.allow:
            if rule.matches(provider, model):
                return Decision(True, f"allowed by {rule.label()}")
        return Decision(False, "no allow rule matches it")

    def refusal(
        self, provider: str | None, model: str | None, *, sub_agent: bool = False
    ) -> str | None:
        """None when the pair is allowed, else a one-line reason. With
        `sub_agent`, for the run config that a sub-agent's tool pins: the
        `sub_agent_exceptions` count too."""
        decision = self.decide(provider, model, sub_agent=sub_agent)
        if decision.allowed:
            return None
        return f"model {provider}/{model} is outside the model policy: {decision.why}"

    def route_refusal(self, provider: str | None) -> str | None:
        """None when the restrictions on providers and on data retention let
        the task's data go to `provider`, else why not. For a judge: the
        origin restrictions are about the models the task may move to, so
        they do not apply here."""
        if not provider:
            return None
        for restriction in self.restrictions:
            if restriction.name not in ROUTE_RESTRICTIONS:
                continue
            why = restriction.refusal(provider, "*")
            if why is not None:
                return f"restriction '{restriction.statement}': {why}"
        return None

    def summary(self) -> dict[str, Any]:
        """The policy as the planner reads it (its input carries this). The
        restrictions are given as their statements: `allowed_models` has the
        models that pass them."""
        if self.restrictions:
            return {
                **replace(self, restrictions=()).summary(),
                "restrictions": [r.statement for r in self.restrictions],
                "order": "restrictions first: a pair that fails one is refused,"
                " and no exception passes it. Then exceptions, then deny, then"
                " allow; anything else is refused",
            }
        return {
            "description": self.description,
            "allow": [r.label() for r in self.allow],
            "deny": [
                r.label() + (f" ({r.reason})" if r.reason else "") for r in self.deny
            ],
            "exceptions": [
                r.label() + (f" ({r.reason})" if r.reason else "")
                for r in self.exceptions
            ],
            "sub_agent_exceptions": [
                r.label() + (f" ({r.reason})" if r.reason else "")
                for r in self.sub_agent_exceptions
            ],
            "order": "exceptions, then deny, then allow; anything else is refused",
        }

    @staticmethod
    def refuse_all(reason: str) -> ModelPolicy:
        """A policy that refuses every pair and gives `reason` in each
        refusal. It is not a user policy, so `from_json` does not check it."""
        return ModelPolicy(
            allow=(),
            deny=(Rule("*", "*", reason),),
            description=f"every model refused: {reason}",
        )

    @staticmethod
    def from_json(data: Any, source: str = "the policy") -> ModelPolicy:
        if not isinstance(data, dict):
            raise ModelPolicyError(f"{source} must be a JSON object")
        unknown = set(data) - {
            "description",
            "allow",
            "deny",
            "exceptions",
            "restrictions",
            "sub_agent_exceptions",
        }
        if unknown:
            raise ModelPolicyError(
                f"{source} has unknown key(s) {sorted(unknown)} — a misspelled"
                " rule list would be silently ignored"
            )
        allow = _rules(data.get("allow"), "allow", source)
        if not allow and not data.get("exceptions"):
            raise ModelPolicyError(
                f"{source} allows nothing: give at least one allow rule or exception"
            )
        exceptions = _rules(data.get("exceptions"), "exceptions", source)
        sub_agent_exceptions = _rules(
            data.get("sub_agent_exceptions"), "sub_agent_exceptions", source
        )
        for rule in (*exceptions, *sub_agent_exceptions):
            if _WILDCARDS & set(rule.provider + rule.model):
                raise ModelPolicyError(
                    f"{source}: exception {rule.label()} has a wildcard — an"
                    " exception is one exact provider/model pair"
                )
        return ModelPolicy(
            allow=allow,
            deny=_rules(data.get("deny"), "deny", source),
            exceptions=exceptions,
            description=str(data.get("description") or ""),
            restrictions=_restrictions(data.get("restrictions"), source),
            sub_agent_exceptions=sub_agent_exceptions,
        )

    @staticmethod
    def load(path: Path) -> ModelPolicy:
        try:
            data = json.loads(path.read_text())
        except OSError as exc:
            raise ModelPolicyError(f"cannot read {path} ({exc})") from exc
        except ValueError as exc:
            raise ModelPolicyError(f"{path} is not valid JSON ({exc})") from exc
        return ModelPolicy.from_json(data, str(path))


def _restrictions(raw: Any, source: str) -> tuple[Restriction, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list):
        raise ModelPolicyError(f"{source}: 'restrictions' must be a list")
    found: list[Restriction] = []
    for entry in raw:
        if (
            not isinstance(entry, dict)
            or not isinstance(entry.get("name"), str)
            or not entry["name"]
            or not isinstance(entry.get("statement"), str)
            or not entry["statement"]
        ):
            raise ModelPolicyError(
                f"{source}: every restriction needs non-empty string 'name' and"
                f" 'statement' fields, got {entry!r}"
            )
        extra = set(entry) - {"name", "statement", "allow", "deny", "otherwise"}
        if extra:
            raise ModelPolicyError(
                f"{source}: restriction {entry['name']!r} has unknown key(s)"
                f" {sorted(extra)}"
            )
        label = f"{source}: restriction {entry['name']!r}"
        found.append(
            Restriction(
                name=entry["name"],
                statement=entry["statement"],
                allow=_rules(entry.get("allow"), "allow", label),
                deny=_rules(entry.get("deny"), "deny", label),
                otherwise=str(entry.get("otherwise") or ""),
            )
        )
    return tuple(found)


def with_restrictions(
    data: dict[str, Any], restrictions: Iterable[Restriction]
) -> dict[str, Any]:
    """A policy as JSON, with `restrictions` added after its own."""
    own = data.get("restrictions")
    return {
        **data,
        "restrictions": [
            *(own if isinstance(own, list) else []),
            *(restriction.to_json() for restriction in restrictions),
        ],
    }


def open_policy(description: str) -> dict[str, Any]:
    """The policy `--models any` stands for when a restriction is stated, as
    JSON: every pair is allowed, and the restrictions decide."""
    return {"description": description, "allow": [{"provider": "*", "model": "*"}]}


def _rules(raw: Any, name: str, source: str) -> tuple[Rule, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list):
        raise ModelPolicyError(f"{source}: '{name}' must be a list of rules")
    rules: list[Rule] = []
    for entry in raw:
        if (
            not isinstance(entry, dict)
            or not isinstance(entry.get("provider"), str)
            or not isinstance(entry.get("model"), str)
            or not entry["provider"]
            or not entry["model"]
        ):
            raise ModelPolicyError(
                f"{source}: every '{name}' rule needs non-empty string 'provider'"
                f" and 'model' fields, got {entry!r}"
            )
        extra = set(entry) - {"provider", "model", "reason"}
        if extra:
            raise ModelPolicyError(
                f"{source}: '{name}' rule {entry!r} has unknown key(s) {sorted(extra)}"
            )
        rules.append(
            Rule(entry["provider"], entry["model"], str(entry.get("reason") or ""))
        )
    return tuple(rules)


def model_pairs(node: Any) -> list[tuple[str | None, str | None]]:
    """Every (provider, model) a request body or a run config sets for the
    SUBJECT task, at any depth: each dict carrying `model_provider_name`
    (the run-config-properties key) contributes its pair. A dict with a
    `model_name` and a run-config `type` but no provider still counts, with
    provider None, so a half-written config is refused, not skipped."""
    found: list[tuple[str | None, str | None]] = []
    if isinstance(node, dict):
        if "model_provider_name" in node or (
            "model_name" in node and node.get("type") == "kiln_agent"
        ):
            provider = node.get("model_provider_name")
            model = node.get("model_name")
            found.append(
                (
                    provider if isinstance(provider, str) else None,
                    model if isinstance(model, str) else None,
                )
            )
        for value in node.values():
            found.extend(model_pairs(value))
    elif isinstance(node, list):
        for value in node:
            found.extend(model_pairs(value))
    return found


def run_config_pair(rc: dict[str, Any]) -> tuple[str | None, str | None]:
    """The (provider, model) of one run config as the API returns it. An MCP
    run config, or one with no properties, has (None, None)."""
    props = rc.get("run_config_properties")
    if not isinstance(props, dict):
        return None, None
    provider = props.get("model_provider_name")
    model = props.get("model_name")
    return (
        provider if isinstance(provider, str) else None,
        model if isinstance(model, str) else None,
    )


def allowed_models(
    policy: ModelPolicy | None, available: Iterable[dict[str, Any]]
) -> list[dict[str, Any]]:
    """The models the server offers that the policy allows, as
    `{"provider", "model", "name"}` rows. `available` is the
    `GET /api/available_models` payload: one entry per provider with a
    `models` list."""
    rows: list[dict[str, str]] = []
    for provider_entry in available:
        if not isinstance(provider_entry, dict):
            continue
        provider = provider_entry.get("provider_id")
        if not isinstance(provider, str):
            continue
        for model in provider_entry.get("models") or []:
            if not isinstance(model, dict) or not isinstance(model.get("id"), str):
                continue
            if policy is not None and not policy.decide(provider, model["id"]).allowed:
                continue
            row: dict[str, Any] = {
                "provider": provider,
                "model": model["id"],
                "name": str(model.get("name") or model["id"]),
            }
            levels = model.get("available_thinking_levels")
            if isinstance(levels, dict) and levels:
                # The server's order, lowest first — a level outside this list
                # is refused by the code probes.
                row["thinking_levels"] = [str(v) for v in levels.values()]
            rows.append(row)
    return rows


POLICY_FILE = "model_policy.json"


def load_policy(run_dir: Path) -> ModelPolicy | None:
    """The run's copy of `--model-policy`. No file or an empty file is no
    policy. A file that is not a valid policy, or that cannot be read, gives
    a policy that refuses every model and names the file. It never raises."""
    path = run_dir / POLICY_FILE
    try:
        if not path.exists() or not path.read_text(encoding="utf-8").strip():
            return None
        return ModelPolicy.load(path)
    except (OSError, ValueError) as exc:  # ModelPolicyError is a ValueError
        detail = str(exc) if str(path) in str(exc) else f"{path}: {exc}"
        return ModelPolicy.refuse_all(f"the policy copy is unreadable ({detail})")
