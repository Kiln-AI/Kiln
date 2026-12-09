from collections.abc import Collection

from kiln_server.access.roles import Role

_SPLITS = ("train", "val", "test")


def _refusal(
    what: str, why: str, alternative: str, guide: str = "train_val_test"
) -> str:
    return f"Refused: {what}. {why}. In its place: {alternative}. The rule is in the Kiln skill: references/knowledge/{guide}.md."


def rows(role: Role, split: str) -> str:
    alternative = (
        "work on the train split (split=train)"
        if split in role.withheld_number_splits
        else f"read this split's result as numbers: a summary endpoint with split={split}, or the paired comparison"
    )
    return _refusal(
        f"the result rows of the {split} split",
        f"This connection does not read the items, rows or traces of a {split} split, so that the split stays a fair measure",
        alternative,
    )


def numbers(role: Role, split: str) -> str:
    allowed = ", ".join(
        name for name in _SPLITS if name not in role.withheld_number_splits
    )
    alternative = f"read the numbers of a split you can read ({allowed})"
    if split == "test":
        alternative += ". Test results are withheld from agents. The user can see them in the Kiln app: give the user the link to the compare view"
    return _refusal(
        f"the scores of the {split} split",
        f"This connection does not read {split} numbers",
        alternative,
    )


def item(kind: str, item_id: str) -> str:
    return _refusal(
        f"{kind} {item_id}",
        "It is an item of a split that this connection does not read, or it was made from one",
        "read an item of the train split, or read this split's result as numbers where your connection can",
    )


def items(count: int, total: int) -> str:
    return _refusal(
        "this list",
        f"{count} of its {total} items are in a split that this connection does not read, so the list is not returned in part",
        "pass filter_id with the tag filter of a split you can read, for example the train split; the eval's splits give each filter",
    )


def bulk(what: str) -> str:
    return _refusal(
        what,
        "It copies many items at once, and this connection does not read the items of every split",
        "read the rows of a split you can read with the results endpoint",
    )


def excluded(missing: Collection[str]) -> str:
    names = [name for name in _SPLITS if name in missing]
    sets = "set " if len(names) == 1 else "sets "
    sets += " and ".join(repr(name) for name in names)
    params = "&".join(f"exclude_eval_sets={name}" for name in names)
    return f"You do not have access to the eval {sets}. Pass {params} to get the records you can access."


def unwritable_tag(tag: str, memory_id: str | None) -> str:
    what = (
        f"the update of memory {memory_id}"
        if memory_id
        else f'a memory write with the tag "{tag}"'
    )
    alternative = (
        "leave this record as it is"
        if memory_id
        else "save the record without this tag"
    )
    return _refusal(
        what,
        f'This connection cannot write the memory tag "{tag}", and cannot change a record that carries it',
        alternative,
        "memory",
    )


def hidden_tag(tag: str) -> str:
    return _refusal(
        f'memory records with the tag "{tag}"',
        "This connection does not read them",
        "list without this tag",
        "memory",
    )


def retrieval() -> str:
    return _refusal(
        "this retrieval search",
        "The corpus could contain inputs of a withheld split",
        "search a corpus that can be checked and contains no held-out inputs",
    )


def subject_state_tools(tools: Collection[str]) -> str:
    return _refusal(
        f"a run whose tools reach the Kiln state tools {', '.join(sorted(tools))}",
        "These tools read and write the project without this connection's split rules, directly or through a code tool or Kiln task tool",
        "use a run config and judge whose tools, and the tools those tools can call, include no call_kiln_api and no memory tool",
    )


def subject_tools_unverifiable(tool_id: str) -> str:
    return _refusal(
        f"a run with the tool {tool_id}",
        "Kiln cannot read or check the tools that this code tool or Kiln task tool can call",
        "use a run config whose code tools and Kiln task tools exist and whose sub-agents are Kiln agents",
    )
