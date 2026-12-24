import os
import tempfile
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
import respx
from fastapi import HTTPException
from fastapi.testclient import TestClient
from kiln_ai.datamodel.model_cache import ModelCache, model_cache_enabled
from kiln_ai.datamodel.strict_mode import strict_mode
from kiln_server.server import tags_metadata

from app.desktop.desktop_server import make_app
from app.desktop.studio_server.webhost import HTMLStaticFiles


@pytest.fixture
def app(monkeypatch):
    # Ensure CORS origins use the default port (5173) regardless of environment
    monkeypatch.delenv("KILN_FRONTEND_PORT", raising=False)
    # A shell's KILN_DISABLE_MODEL_CACHE would keep the lifespan from turning the cache on.
    monkeypatch.delenv("KILN_DISABLE_MODEL_CACHE", raising=False)
    # an app based on a mock studio path (skipping remote model list loading)
    with (
        tempfile.TemporaryDirectory() as temp_dir,
        patch(
            "app.desktop.desktop_server.refresh_model_list_background"
        ) as mock_refresh_model_list_background,
    ):
        mock_refresh_model_list_background.return_value = None
        os.makedirs(temp_dir, exist_ok=True)
        with patch(
            "app.desktop.studio_server.webhost.studio_path", new=lambda: temp_dir
        ):
            from app.desktop.studio_server.webhost import studio_path

            assert studio_path() == temp_dir  # Verify the patch is working
            yield make_app()


@pytest.fixture
def client(app):
    with TestClient(app) as client:
        yield client


def test_the_models_dev_cache_is_off_under_the_test_suite(client):
    assert client.app.state.models_dev_cache.enabled is False


def test_lifespan_closes_the_models_dev_cache():
    with (
        tempfile.TemporaryDirectory() as temp_dir,
        patch("app.desktop.studio_server.webhost.studio_path", new=lambda: temp_dir),
    ):
        app = make_app()
        cache = MagicMock()
        cache.aclose = AsyncMock()
        app.state.models_dev_cache = cache
        with TestClient(app):
            cache.aclose.assert_not_awaited()
        cache.aclose.assert_awaited_once()


def test_ping(client):
    response = client.get("/ping")
    assert response.status_code == 200
    assert response.json() == "pong"


# Check that the server is running in strict datamodel mode
def test_strict_mode(client):
    assert strict_mode()


def test_lifespan_enables_model_cache_and_restores_it(app):
    assert not model_cache_enabled()

    with TestClient(app):
        assert model_cache_enabled()

    assert not model_cache_enabled()


@pytest.mark.parametrize("env_value, expect_enabled", [("true", False), (None, True)])
def test_lifespan_applies_disable_model_cache(
    app, monkeypatch, env_value, expect_enabled
):
    if env_value is not None:
        monkeypatch.setenv("KILN_DISABLE_MODEL_CACHE", env_value)
    # On before startup, so the shutdown restore would turn a cache that was only
    # switched off back on.
    cache = ModelCache(enabled=True)
    monkeypatch.setattr(ModelCache, "_shared_instance", cache)

    with TestClient(app):
        assert cache.enabled is expect_enabled

    assert cache.enabled is expect_enabled


@pytest.fixture
def ollama_server():
    with (
        patch(
            "app.desktop.studio_server.provider_api.ollama_base_url",
            return_value="http://ollama.test:11434",
        ),
        respx.mock(base_url="http://ollama.test:11434") as router,
    ):
        yield router


def test_connect_ollama_success(client, ollama_server):
    ollama_server.get("/api/tags").mock(
        return_value=httpx.Response(200, json={"models": [{"model": "phi3.5:latest"}]})
    )
    ollama_server.get("/api/version").mock(
        return_value=httpx.Response(200, json={"version": "0.5.0"})
    )
    response = client.post("/api/provider/ollama/connect")
    assert response.status_code == 200
    assert response.json() == {
        "message": "Ollama connected",
        "supported_models": ["phi3.5:latest"],
        "supported_embedding_models": [],
        "untested_models": [],
        "version": "0.5.0",
    }


def test_connect_ollama_connection_error(client, ollama_server):
    ollama_server.get("/api/tags").mock(side_effect=httpx.ConnectError("refused"))
    response = client.post("/api/provider/ollama/connect")
    assert response.status_code == 417
    assert response.json() == {
        "message": "Failed to connect. Ensure Ollama app is running."
    }


def test_connect_ollama_general_exception(client, ollama_server):
    ollama_server.get("/api/tags").mock(side_effect=Exception("Test exception"))
    response = client.post("/api/provider/ollama/connect")
    assert response.status_code == 500
    assert response.json() == {"message": "Failed to connect to Ollama: Test exception"}


def test_connect_ollama_no_models(client, ollama_server):
    ollama_server.get("/api/tags").mock(
        return_value=httpx.Response(200, json={"models": []})
    )
    ollama_server.get("/api/version").mock(return_value=httpx.Response(404))
    response = client.post("/api/provider/ollama/connect")
    assert response.status_code == 200
    r = response.json()
    assert (
        r["message"]
        == "Ollama is running, but no supported models are installed. Install one or more supported model, like 'ollama pull phi3.5'."
    )
    assert r["supported_models"] == []
    assert r["untested_models"] == []


@pytest.mark.parametrize(
    "origin_template",
    [
        "http://localhost:PORT",
        "http://127.0.0.1:PORT",
        "https://localhost:PORT",
        "https://127.0.0.1:PORT",
    ],
)
def test_cors_allowed_origins(client, origin_template):
    port = os.environ.get("KILN_FRONTEND_PORT", "5173")
    origin = origin_template.replace("PORT", port)
    response = client.get("/ping", headers={"Origin": origin})
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == origin


@pytest.mark.parametrize(
    "origin",
    [
        "http://example.com",
        "https://kiln.app",
        "http://192.168.1.100",
        "http://localhost.com",
        "http://127.0.0.2",
        "http://127.0.0.2.com",
    ],
)
def test_cors_blocked_origins(client, origin):
    response = client.get("/ping", headers={"Origin": origin})
    assert response.status_code == 200
    assert "access-control-allow-origin" not in response.headers


def create_studio_test_file(relative_path):
    from app.desktop.studio_server.webhost import studio_path

    full_path = os.path.join(studio_path(), relative_path)
    os.makedirs(os.path.dirname(full_path), exist_ok=True)
    with open(full_path, "w") as f:
        f.write("<html><body>Test</body></html>")
    return full_path


def test_cors_no_origin(client):
    # Create index.html in the mock studio path
    create_studio_test_file("index.html")

    # Use the client to get the root path
    response = client.get("/")

    # Assert the response
    assert response.status_code == 200
    assert "access-control-allow-origin" not in response.headers


class TestHTMLStaticFiles:
    @pytest.fixture
    def html_static_files(self):
        import os
        import tempfile

        self.test_dir = tempfile.mkdtemp()
        with open(os.path.join(self.test_dir, "existing_file"), "w") as f:
            f.write("Test content")
        return HTMLStaticFiles(directory=self.test_dir, html=True)

    @pytest.mark.asyncio
    async def test_get_response_existing_file(self, html_static_files):
        with patch("fastapi.staticfiles.StaticFiles.get_response") as mock_get_response:
            mock_response = MagicMock()
            mock_get_response.return_value = mock_response

            response = await html_static_files.get_response("existing_file", {})

            assert response == mock_response
            mock_get_response.assert_called_once_with("existing_file", {})

    @pytest.mark.asyncio
    async def test_get_response_html_fallback(self, html_static_files):
        with patch("fastapi.staticfiles.StaticFiles.get_response") as mock_get_response:

            def side_effect(path, scope):
                if path.endswith(".html"):
                    return MagicMock()
                raise HTTPException(status_code=404)

            mock_get_response.side_effect = side_effect

            response = await html_static_files.get_response("non_existing_file", {})

            assert response is not None
            assert mock_get_response.call_count == 2
            mock_get_response.assert_any_call("non_existing_file", {})
            mock_get_response.assert_any_call("non_existing_file.html", {})

    @pytest.mark.asyncio
    async def test_get_response_not_found(self, html_static_files):
        with patch("fastapi.staticfiles.StaticFiles.get_response") as mock_get_response:
            mock_get_response.side_effect = HTTPException(status_code=404)

            with pytest.raises(HTTPException):
                await html_static_files.get_response("non_existing_file", {})


@pytest.mark.asyncio
async def test_setup_route(client):
    # Ensure studio_path exists
    create_studio_test_file("index.html")
    create_studio_test_file("path.html")
    create_studio_test_file("nested/index.html")

    # root index.html
    response = client.get("/")
    assert response.status_code == 200
    assert response.text == "<html><body>Test</body></html>"
    # setup.html
    response = client.get("/path")
    assert response.status_code == 200
    assert response.text == "<html><body>Test</body></html>"
    # nested index.html
    response = client.get("/nested")
    assert response.status_code == 200
    assert response.text == "<html><body>Test</body></html>"
    # non existing file

    # expected 404
    with pytest.raises(Exception):
        client.get("/non_existing_file")
    with pytest.raises(Exception):
        client.get("/nested/non_existing_file")


def test_custom_string_types_have_openapi_constraints(client):
    """Custom string types like FilenameString must surface minLength/maxLength in the OpenAPI schema.

    These constraints come from StringConstraints in the Annotated type definition,
    not from individual Field() calls. If this test fails, a custom string type is
    missing StringConstraints (see FilenameString in basemodel.py for the pattern).
    """
    schema = client.app.openapi()
    schemas = schema.get("components", {}).get("schemas", {})

    # Task.name uses FilenameString (max=120)
    task_name = schemas["Task"]["properties"]["name"]
    assert task_name.get("maxLength") == 120, (
        "FilenameString should surface maxLength=120 in OpenAPI schema"
    )
    assert task_name.get("minLength") == 1, (
        "FilenameString should surface minLength=1 in OpenAPI schema"
    )

    # TaskRequirement.name uses FilenameStringShort (max=32)
    req_name = schemas["TaskRequirement"]["properties"]["name"]
    assert req_name.get("maxLength") == 32, (
        "FilenameStringShort should surface maxLength=32 in OpenAPI schema"
    )
    assert req_name.get("minLength") == 1, (
        "FilenameStringShort should surface minLength=1 in OpenAPI schema"
    )

    # SkillCreationRequest.name uses SkillNameString (max=64)
    skill_name = schemas["SkillCreationRequest"]["properties"]["name"]
    assert skill_name.get("maxLength") == 64, (
        "SkillNameString should surface maxLength=64 in OpenAPI schema"
    )
    assert skill_name.get("minLength") == 1, (
        "SkillNameString should surface minLength=1 in OpenAPI schema"
    )


def test_eval_result_and_validation_error_schema(client):
    schema = client.app.openapi()
    components = schema["components"]["schemas"]
    score = components["EvalRunWithTrace"]["properties"]["eval_run"]
    assert score["$ref"] == "#/components/schemas/EvalRun"
    assert "scores" in components["EvalRun"]["properties"]

    base = "/api/projects/{project_id}/tasks/{task_id}"
    for route in (
        "/runs/{run_id}/trace_text",
        "/run_configs/{run_config_id}/smell_check",
        "/run_configs/{run_config_id}/eval_detectability",
        "/run_configs/comparison",
        "/evals/{eval_id}/eval_config/{eval_config_id}/run_config/{run_config_id}/changed_cases",
        "/evals/{eval_id}/eval_config/{eval_config_id}/run_config/{run_config_id}/changed_cases/counts",
        "/evals/{eval_id}/eval_config/{eval_config_id}/run_config/{run_config_id}/paired_comparison",
    ):
        content = schema["paths"][base + route]["get"]["responses"]["422"]["content"]
        assert content == {
            "application/json": {
                "schema": {"$ref": "#/components/schemas/ValidationErrorResponse"}
            }
        }


def test_api_parameter_descriptions(client):
    """Every API path and query parameter must have a description."""
    schema = client.app.openapi()

    missing = []
    for path, methods in schema.get("paths", {}).items():
        for method, op in methods.items():
            if not isinstance(op, dict):
                continue
            for param in op.get("parameters", []):
                if not param.get("description"):
                    missing.append(
                        f"{method.upper()} {path} param={param.get('name', '?')}"
                    )

    assert not missing, (
        f"{len(missing)} parameters missing descriptions (use Path/Query with description=):\n"
        + "\n".join(f"  {x}" for x in missing)
    )


def test_all_routes_have_tags(client):
    """Every API route must have at least one tag assigned."""
    app = client.app
    untagged = []
    for route in app.routes:
        if not hasattr(route, "methods"):
            continue
        # Skip non-API routes (static files, scalar docs)
        path = getattr(route, "path", "")
        if not path.startswith("/api/") and path != "/ping":
            continue
        tags = getattr(route, "tags", None)
        if not tags:
            untagged.append(f"{','.join(route.methods)} {path}")
    assert untagged == [], f"Routes missing tags: {untagged}"


def test_all_tags_are_documented(client):
    """Every tag used on a route must be documented in tags_metadata, and vice versa."""
    documented_tags = {t["name"] for t in tags_metadata}

    app = client.app
    used_tags: set[str] = set()
    for route in app.routes:
        if not hasattr(route, "methods"):
            continue
        for tag in getattr(route, "tags", []):
            used_tags.add(tag)

    undocumented = used_tags - documented_tags
    assert undocumented == set(), (
        f"Tags used on routes but not documented in tags_metadata: {undocumented}. "
        "Either use an existing documented tag, or add a new entry to tags_metadata in server.py."
    )

    unused = documented_tags - used_tags
    assert unused == set(), (
        f"Tags documented in tags_metadata but not used on any route: {unused}. "
        "Remove unused tag entries from tags_metadata in server.py."
    )
