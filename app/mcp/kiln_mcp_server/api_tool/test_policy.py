import pytest
from starlette.requests import Request

from kiln_mcp_server.api_tool.policy import scope_for_request


@pytest.mark.parametrize(
    "params, expected",
    [({}, "chat"), ({"role": "open"}, "open"), ({"role": "tuner_val"}, "tuner_val")],
)
def test_connection_role(params, expected):
    request = Request({"type": "http", "path_params": params})
    assert scope_for_request(request).role == expected


def test_no_request_uses_default_role():
    assert scope_for_request(None).role == "chat"
