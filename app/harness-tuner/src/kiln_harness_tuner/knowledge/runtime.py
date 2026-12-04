"""Read the optimization knowledge distributed with the Kiln MCP server."""

from kiln_mcp_server.skill_checks.knowledge_load import KnowledgeBase, load
from kiln_mcp_server.skill_checks.knowledge_schema import default_root


def installed_knowledge() -> KnowledgeBase:
    root = default_root()
    area = root / "references" / "improving_agents"
    if not area.is_dir():
        raise FileNotFoundError(f"Missing Kiln optimization knowledge in {area}")
    return load(root)
