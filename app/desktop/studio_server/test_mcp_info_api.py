import pytest
from fastapi.testclient import TestClient
from kiln_server.access import DEFAULT_MCP_ROLE, ROLES
from kiln_server.access.guard import ROLE_HEADER

from app.desktop.desktop_server import make_app


@pytest.fixture(scope="module")
def app():
    return make_app()


def test_discovery_describes_the_running_server(kiln_mcp_tmp_root):
    with TestClient(make_app()) as client:
        data = client.get("/api/mcp/info").json()
        assert data["default_role"] == DEFAULT_MCP_ROLE.name
        assert data["default_url_path"] == "/mcp"
        assert {r["role"] for r in data["roles"]} == ROLES.keys()
        for row in data["roles"]:
            folder = kiln_mcp_tmp_root / row["role"]
            assert folder.is_dir()
            assert row == {
                "role": row["role"],
                "url_path": f"/mcp/{row['role']}",
                "saved_files_folder": str(folder),
                "saved_files_folder_real": str(folder.resolve()),
            }


@pytest.mark.parametrize("role", ROLES)
def test_discovery_refuses_scoped_calls(app, role):
    response = TestClient(app).get("/api/mcp/info", headers={ROLE_HEADER: role})
    assert response.status_code == 403
    assert set(response.json()) == {"message"}
