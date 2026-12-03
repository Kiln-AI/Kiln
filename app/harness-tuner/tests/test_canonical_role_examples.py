"""Each shared-role procedure demonstrates an endpoint in its cited native API docs."""

import json
import re
from pathlib import Path

import pytest

from kiln_harness_tuner.comparison_evidence import JOB_PROFILES
from kiln_harness_tuner.dispatch.candidate_run import procedure

SKILL = Path(__file__).resolve().parents[2] / "mcp/kiln_mcp_server/skill"


@pytest.mark.parametrize("job", sorted(JOB_PROFILES))
def test_role_example_cites_its_native_endpoint(job):
    # The desktop integration test exercises these calls through the real role MCP.
    # The tuner's own suite also verifies that dispatch gives every job a procedure
    # that tells the agent where to read the schema for its example.
    page = (SKILL / procedure(job)).read_text(encoding="utf-8")
    schemas = re.findall(r"references/knowledge/api_docs/[\w-]+\.md", page)
    routes = []
    for file in schemas:
        doc = (SKILL / file).read_text(encoding="utf-8")
        route = re.search(r"^\*\*(GET|POST|PATCH|DELETE) (/[\w/{}/-]*)\*\*$", doc, re.M)
        if route:
            method, path = route.groups()
            routes.append((method, re.sub(r"\{\w+\}", "[^/]+", path)))

    examples = re.findall(r"^```json\n(.*?)\n```", page, re.M | re.S)
    assert examples, job
    for example in examples:
        request = json.loads(example)
        assert any(
            request["method"] == method and re.fullmatch(path, request["url_path"])
            for method, path in routes
        ), (job, request, schemas)
