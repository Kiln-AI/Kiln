import pytest
from fastapi import Depends, FastAPI, Request
from fastapi.testclient import TestClient

from kiln_server.access import NO_ROLE
from kiln_server.access.guard import ROLE_HEADER, role_guard
from kiln_server.utils.agent_checks import ALLOW_AGENT, CHAT, roles


@pytest.fixture
def client():
    app = FastAPI(dependencies=[Depends(role_guard)])

    @app.get("/read", openapi_extra=roles(ALLOW_AGENT, CHAT))
    def read(request: Request):
        return request.state.role.name

    @app.get("/undeclared")
    def undeclared():
        return "reachable"

    return TestClient(app)


@pytest.mark.parametrize(
    "values", [[""], ["unknown"], ["chat", "open"], ["chat", "chat"], ["chat, open"]]
)
def test_malformed_role_header_is_rejected(client, values):
    response = client.get("/read", headers=[(ROLE_HEADER, v) for v in values])
    assert response.status_code == 400
    assert "Unknown role" in response.json()["detail"]


def test_undeclared_route_fails_closed_for_role(client):
    assert client.get("/undeclared", headers={ROLE_HEADER: "open"}).status_code == 403
    assert client.get("/undeclared").status_code == 200


def test_request_scoped_role(client):
    assert client.get("/read", headers={ROLE_HEADER: "chat"}).json() == "chat"
    assert client.get("/read").json() == NO_ROLE.name
