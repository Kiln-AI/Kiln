"""The role examples shipped by Kiln use each job's authorized action schemas."""

import json
import re
from pathlib import Path
from typing import get_args, get_origin, get_type_hints

import pytest

from kiln_harness_tuner.gateway.ops import OPS, ROLE_OPS, Gateway

PROCEDURES = (
    Path(__file__).resolve().parents[2]
    / "mcp/kiln_mcp_server/skill/references/client_guidance/harness_tuner"
)


@pytest.mark.parametrize("job", sorted(ROLE_OPS))
def test_role_example_matches_its_job(job):
    procedure = (PROCEDURES / f"{job}.md").read_text(encoding="utf-8")
    examples = re.findall(r"^```json\n(.*?)\n```", procedure, re.MULTILINE | re.DOTALL)
    assert examples
    for example in examples:
        request = json.loads(example)
        if job == "preflight":
            assert request == {"method": "GET", "url_path": "/ping"}
            assert "response body is the string pong" in procedure
            continue

        assert request["method"] == "POST"
        prefix = "/api/harness_tuner/actions/"
        assert request["url_path"].startswith(prefix)
        action = request["url_path"][len(prefix) :]
        assert action in ROLE_OPS[job]
        OPS[action].request.model_validate(request["body"])

        # The job server projects private responses through these operation models.
        result_type = get_type_hints(getattr(Gateway, action))["return"]
        fields = re.search(r"Response body fields: (.+)\.", procedure)
        assert fields is not None
        paths = re.findall(r"`([\w.\[\]]+)`", fields[1])
        assert paths
        for path in paths:
            current = result_type
            for step in path.split("."):
                field = step.removesuffix("[]")
                if field:
                    assert field in current.model_fields, (job, path)
                    current = current.model_fields[field].annotation
                if step.endswith("[]"):
                    assert get_origin(current) is list, (job, path)
                    current = get_args(current)[0]
