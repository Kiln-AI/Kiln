import ast
from pathlib import Path

from kiln_server.access import ROLES, TUNER_ALL
from kiln_server.access import roles as role_definitions


def test_roles_are_data_outside_the_route_guard():
    repo = Path(__file__).resolve().parents[4]
    declarations = Path(role_definitions.__file__).resolve()
    guard = declarations.with_name("guard.py")
    offenders = []
    for package in (
        "libs/core/kiln_ai",
        "libs/server/kiln_server",
        "app/desktop",
        "app/mcp/kiln_mcp_server",
    ):
        for path in (repo / package).rglob("*.py"):
            if (
                path.name.startswith("test_")
                or path.name == "conftest.py"
                or path == declarations
            ):
                continue
            for node in ast.walk(ast.parse(path.read_bytes())):
                if (
                    isinstance(node, ast.Constant)
                    and isinstance(node.value, str)
                    and node.value in TUNER_ALL
                ):
                    offenders.append((path, node.lineno))
                if isinstance(node, ast.MatchValue):
                    operands = [node.value]
                elif isinstance(node, ast.Compare):
                    operands = [node.left, *node.comparators]
                else:
                    continue
                for operand in operands:
                    if (
                        isinstance(operand, ast.Constant)
                        and isinstance(operand.value, str)
                        and operand.value in ROLES
                    ):
                        offenders.append((path, node.lineno))
                    if (
                        path != guard
                        and isinstance(operand, ast.Attribute)
                        and operand.attr == "name"
                        and isinstance(operand.value, ast.Name)
                        and "role" in operand.value.id
                    ):
                        offenders.append((path, node.lineno))
    assert not offenders
