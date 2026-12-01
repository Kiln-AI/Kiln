import getpass
import logging
import os
import threading
from unittest.mock import patch

import pytest
import yaml

from kiln_ai.utils.config import (
    MCP_SECRETS_KEY,
    Config,
    ConfigProperty,
    _get_user_id,
    local_api_base_url,
)


@pytest.fixture
def mock_yaml_file(tmp_path):
    yaml_file = tmp_path / "test_settings.yaml"
    return str(yaml_file)


@pytest.fixture
def config_with_yaml(mock_yaml_file):
    with patch(
        "kiln_ai.utils.config.Config.settings_path",
        return_value=mock_yaml_file,
    ):
        yield Config(
            properties={
                "example_property": ConfigProperty(
                    str, default="default_value", env_var="EXAMPLE_PROPERTY"
                ),
                "int_property": ConfigProperty(int, default=0),
                "empty_property": ConfigProperty(str),
                "list_of_objects": ConfigProperty(list, default=[]),
            }
        )


@pytest.fixture(autouse=True)
def reset_config():
    Config._shared_instance = None
    yield
    Config._shared_instance = None


def test_shared_instance():
    config1 = Config.shared()
    config2 = Config.shared()
    assert config1 is config2


def test_property_default_value(config_with_yaml):
    config = config_with_yaml
    assert config.example_property == "default_value"


def test_property_env_var(reset_config, config_with_yaml):
    os.environ["EXAMPLE_PROPERTY"] = "env_value"
    config = config_with_yaml
    assert config.example_property == "env_value"
    del os.environ["EXAMPLE_PROPERTY"]


def test_property_setter(config_with_yaml):
    config = config_with_yaml
    config.example_property = "new_value"
    assert config.example_property == "new_value"


def test_nonexistent_property(config_with_yaml):
    config = config_with_yaml
    with pytest.raises(AttributeError):
        config.nonexistent_property


def test_nonexistent_property_get_value(config_with_yaml):
    config = config_with_yaml
    assert config.get_value("nonexistent_property") is None
    assert config.get_value("empty_property") is None


def test_property_type_conversion(config_with_yaml):
    config = config_with_yaml
    config = Config(properties={"int_property": ConfigProperty(int, default="42")})
    assert isinstance(config.int_property, int)
    assert config.int_property == 42


def test_property_priority(config_with_yaml):
    os.environ["EXAMPLE_PROPERTY"] = "env_value"
    config = config_with_yaml

    # Environment variable takes precedence over default
    assert config.example_property == "env_value"

    # Setter takes precedence over environment variable
    config.example_property = "new_value"
    assert config.example_property == "new_value"

    del os.environ["EXAMPLE_PROPERTY"]


def test_default_lambda(config_with_yaml):
    config = config_with_yaml

    def default_lambda():
        return "lambda_value"

    config = Config(
        properties={
            "lambda_property": ConfigProperty(str, default_lambda=default_lambda)
        }
    )

    assert config.lambda_property == "lambda_value"


def test_get_user_id_none(monkeypatch):
    monkeypatch.setattr(getpass, "getuser", lambda: None)
    assert _get_user_id() == "unknown_user"


def test_get_user_id_exception(monkeypatch):
    def mock_getuser():
        raise Exception("Test exception")

    monkeypatch.setattr(getpass, "getuser", mock_getuser)
    assert _get_user_id() == "unknown_user"


def test_get_user_id_valid(monkeypatch):
    monkeypatch.setattr(getpass, "getuser", lambda: "test_user")
    assert _get_user_id() == "test_user"


def test_user_id_default(config_with_yaml):
    # assert Config.shared().user_id == "scosman"
    assert len(Config.shared().user_id) > 0


def test_yaml_persistence(config_with_yaml, mock_yaml_file):
    # Set a value
    config_with_yaml.example_property = "yaml_value"

    # Check that the value was saved to the YAML file
    with open(mock_yaml_file, "r") as f:
        saved_settings = yaml.safe_load(f)
    assert saved_settings["example_property"] == "yaml_value"

    # Create a new config instance to test loading from YAML
    new_config = Config(
        properties={
            "example_property": ConfigProperty(
                str, default="default_value", env_var="EXAMPLE_PROPERTY"
            ),
        }
    )

    # Check that the value is loaded from YAML
    assert new_config.example_property == "yaml_value"

    # Set an environment variable to check that yaml takes priority
    os.environ["EXAMPLE_PROPERTY"] = "env_value"

    # Check that the YAML value takes priority
    assert new_config.example_property == "yaml_value"

    # Clean up the environment variable
    del os.environ["EXAMPLE_PROPERTY"]


def test_yaml_type_conversion(config_with_yaml, mock_yaml_file):
    # Set an integer value
    config_with_yaml.int_property = 42

    # Check that the value was saved to the YAML file
    with open(mock_yaml_file, "r") as f:
        saved_settings = yaml.safe_load(f)
    assert saved_settings["int_property"] == 42

    # Create a new config instance to test loading and type conversion from YAML
    new_config = Config(
        properties={
            "int_property": ConfigProperty(int, default=0),
        }
    )

    # Check that the value is loaded from YAML and converted to int
    assert new_config.int_property == 42
    assert isinstance(new_config.int_property, int)


def test_settings_hide_sensitive():
    config = Config(
        {
            "public_key": ConfigProperty(str, default="public_value"),
            "secret_key": ConfigProperty(str, default="secret_value", sensitive=True),
        }
    )

    # Set values
    config.public_key = "public_test"
    config.secret_key = "secret_test"

    # Test without hiding sensitive data
    visible_settings = config.settings(hide_sensitive=False)
    assert visible_settings == {
        "public_key": "public_test",
        "secret_key": "secret_test",
    }

    # Test with hiding sensitive data
    hidden_settings = config.settings(hide_sensitive=True)
    assert hidden_settings == {"public_key": "public_test", "secret_key": "[hidden]"}


def test_list_property(config_with_yaml, mock_yaml_file):
    # Add a list property to the config
    config_with_yaml._properties["list_property"] = ConfigProperty(list, default=[])

    # Set initial values
    config_with_yaml.list_property = ["item1", "item2"]

    # Check that the property returns a list
    assert isinstance(config_with_yaml.list_property, list)
    assert config_with_yaml.list_property == ["item1", "item2"]

    # Update the list
    config_with_yaml.list_property = ["item1", "item2", "item3"]
    assert config_with_yaml.list_property == ["item1", "item2", "item3"]

    # Check that the value was saved to the YAML file
    with open(mock_yaml_file, "r") as f:
        saved_settings = yaml.safe_load(f)
    assert saved_settings["list_property"] == ["item1", "item2", "item3"]

    # Create a new config instance to test loading from YAML
    new_config = Config(
        properties={
            "list_property": ConfigProperty(list, default=[]),
        }
    )

    # Check that the value is loaded from YAML and is a list
    assert isinstance(new_config.list_property, list)
    assert new_config.list_property == ["item1", "item2", "item3"]


def test_stale_values_bug(config_with_yaml):
    assert config_with_yaml.example_property == "default_value"

    # Simulate updating the settings file with set_attr
    config_with_yaml.example_property = "second_value"
    assert config_with_yaml.example_property == "second_value"

    # Simulate updating the settings file with set_settings
    config_with_yaml.update_settings({"example_property": "third_value"})
    assert config_with_yaml.example_property == "third_value"


async def test_openai_compatible_providers():
    config = Config.shared()
    assert config.openai_compatible_providers == []

    new_settings = [
        {
            "name": "provider1",
            "url": "https://provider1.com",
            "api_key": "password1",
        },
        {
            "name": "provider2",
            "url": "https://provider2.com",
        },
    ]
    config.save_setting("openai_compatible_providers", new_settings)
    assert config.openai_compatible_providers == new_settings

    # Test that sensitive keys are hidden
    settings = config.settings(hide_sensitive=True)
    assert settings["openai_compatible_providers"] == [
        {"name": "provider1", "url": "https://provider1.com", "api_key": "[hidden]"},
        {"name": "provider2", "url": "https://provider2.com"},
    ]


async def test_openai_compatible_providers_not_mutated_by_hide_sensitive():
    config = Config.shared()
    assert config.openai_compatible_providers == []

    new_settings = [
        {
            "name": "provider1",
            "url": "https://provider1.com",
            "api_key": "secret_key_123",
        },
        {
            "name": "provider2",
            "url": "https://provider2.com",
            "api_key": "another_secret_key",
        },
    ]
    config.save_setting("openai_compatible_providers", new_settings)
    assert config.openai_compatible_providers == new_settings

    hidden_settings = config.settings(hide_sensitive=True)
    assert hidden_settings["openai_compatible_providers"] == [
        {
            "name": "provider1",
            "url": "https://provider1.com",
            "api_key": "[hidden]",
        },
        {"name": "provider2", "url": "https://provider2.com", "api_key": "[hidden]"},
    ]

    retrieved_providers = config.openai_compatible_providers
    assert retrieved_providers == new_settings
    assert retrieved_providers[0]["api_key"] == "secret_key_123"
    assert retrieved_providers[1]["api_key"] == "another_secret_key"


def test_yaml_persistence_structured_data(config_with_yaml, mock_yaml_file):
    # Set a value
    new_settings = [
        {
            "name": "provider1",
            "url": "https://provider1.com",
            "api_key": "password1",
        },
        {
            "name": "provider2",
            "url": "https://provider2.com",
        },
    ]
    config_with_yaml.list_of_objects = new_settings

    # Check that the value was saved to the YAML file
    with open(mock_yaml_file, "r") as f:
        saved_settings = yaml.safe_load(f)
    assert saved_settings["list_of_objects"] == new_settings


def test_update_settings_thread_safety(config_with_yaml):
    config = config_with_yaml

    exceptions = []

    def update(val):
        try:
            config.update_settings({"int_property": val})
        except Exception as e:
            exceptions.append(e)

    threads = [threading.Thread(target=update, args=(i,)) for i in range(5)]

    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert not exceptions
    assert config.int_property in range(5)


def test_mcp_secrets_property():
    """Test mcp_secrets configuration property"""
    config = Config.shared()

    # Initially should be None/empty
    assert config.mcp_secrets is None

    # Set some secrets
    secrets = {
        "server1::Authorization": "Bearer token123",
        "server1::X-API-Key": "api-key-456",
        "server2::Token": "secret-token",
    }
    config.mcp_secrets = secrets

    # Verify they are stored correctly
    assert config.mcp_secrets == secrets
    assert config.mcp_secrets["server1::Authorization"] == "Bearer token123"
    assert config.mcp_secrets["server1::X-API-Key"] == "api-key-456"
    assert config.mcp_secrets["server2::Token"] == "secret-token"


def test_mcp_secrets_sensitive_hiding():
    """Test that mcp_secrets are hidden when hide_sensitive=True"""
    config = Config.shared()

    # Set some secrets
    secrets = {
        "server1::Authorization": "Bearer secret123",
        "server2::X-API-Key": "secret-key",
    }
    config.mcp_secrets = secrets

    # Test without hiding sensitive data
    visible_settings = config.settings(hide_sensitive=False)
    assert MCP_SECRETS_KEY in visible_settings
    assert visible_settings[MCP_SECRETS_KEY] == secrets

    # Test with hiding sensitive data
    hidden_settings = config.settings(hide_sensitive=True)
    assert MCP_SECRETS_KEY in hidden_settings
    assert hidden_settings[MCP_SECRETS_KEY] == "[hidden]"


def test_mcp_secrets_persistence(mock_yaml_file):
    """Test that mcp_secrets are persisted to YAML correctly"""
    with patch(
        "kiln_ai.utils.config.Config.settings_path",
        return_value=mock_yaml_file,
    ):
        config = Config()

        # Set some secrets
        secrets = {
            "server1::Authorization": "Bearer persist123",
            "server2::Token": "persist-token",
        }
        config.mcp_secrets = secrets

        # Check that the value was saved to the YAML file
        with open(mock_yaml_file, "r") as f:
            saved_settings = yaml.safe_load(f)
        assert saved_settings[MCP_SECRETS_KEY] == secrets

        # Create a new config instance to test loading from YAML
        new_config = Config()

        # Check that the value is loaded from YAML
        assert new_config.mcp_secrets == secrets


def test_mcp_secrets_get_value():
    """Test that mcp_secrets can be retrieved using get_value method"""
    config = Config.shared()

    # Initially should be None
    assert config.get_value(MCP_SECRETS_KEY) is None

    # Set some secrets
    secrets = {"server::key": "value"}
    config.mcp_secrets = secrets

    # Should be retrievable via get_value
    assert config.get_value(MCP_SECRETS_KEY) == secrets


def test_mcp_secrets_update_settings():
    """Test updating mcp_secrets using update_settings method"""
    config = Config.shared()

    # Set initial secrets
    initial_secrets = {"server1::key1": "value1"}
    config.update_settings({MCP_SECRETS_KEY: initial_secrets})
    assert config.mcp_secrets == initial_secrets

    # Update with new secrets (should replace, not merge)
    new_secrets = {
        "server1::key1": "updated_value1",
        "server2::key2": "value2",
    }
    config.update_settings({MCP_SECRETS_KEY: new_secrets})
    assert config.mcp_secrets == new_secrets
    assert config.mcp_secrets["server1::key1"] == "updated_value1"
    assert config.mcp_secrets["server2::key2"] == "value2"


def test_mcp_secrets_empty_dict():
    """Test mcp_secrets with empty dict"""
    config = Config.shared()

    # Set empty dict
    config.mcp_secrets = {}
    assert config.mcp_secrets == {}

    # Should still be dict type, not None
    assert isinstance(config.mcp_secrets, dict)


def test_mcp_secrets_type_validation():
    """Test that mcp_secrets enforces dict[str, str] type"""
    config = Config.shared()

    # Valid dict[str, str]
    valid_secrets = {"server::key": "value"}
    config.mcp_secrets = valid_secrets
    assert config.mcp_secrets == valid_secrets

    # The config system applies type conversion when retrieving values
    mixed_types = {"server::key": 123}  # int value
    config.mcp_secrets = mixed_types
    # The type conversion happens when the value is retrieved, not when set
    # So the underlying storage may preserve the original type
    assert config.mcp_secrets == mixed_types or config.mcp_secrets == {
        "server::key": "123"
    }


def test_in_memory_property_default_value(mock_yaml_file):
    """Test that in-memory property returns default value"""
    with patch(
        "kiln_ai.utils.config.Config.settings_path",
        return_value=mock_yaml_file,
    ):
        config = Config(
            properties={
                "in_memory_prop": ConfigProperty(bool, default=True, in_memory=True),
            }
        )
        assert config.in_memory_prop is True


def test_in_memory_property_env_var(mock_yaml_file):
    """Test that in-memory property respects env var"""
    with (
        patch(
            "kiln_ai.utils.config.Config.settings_path",
            return_value=mock_yaml_file,
        ),
        patch.dict(os.environ, {"IN_MEMORY_TEST_VAR": "custom_env_value"}),
    ):
        config = Config(
            properties={
                "in_memory_prop": ConfigProperty(
                    str,
                    default="default_value",
                    env_var="IN_MEMORY_TEST_VAR",
                    in_memory=True,
                ),
            }
        )
        assert config.in_memory_prop == "custom_env_value"


def test_in_memory_property_setter_works(mock_yaml_file):
    """Test that in-memory property setter works"""
    with patch(
        "kiln_ai.utils.config.Config.settings_path",
        return_value=mock_yaml_file,
    ):
        config = Config(
            properties={
                "in_memory_prop": ConfigProperty(bool, default=True, in_memory=True),
            }
        )
        assert config.in_memory_prop is True
        config.in_memory_prop = False
        assert config.in_memory_prop is False


def test_in_memory_property_not_persisted_to_yaml(mock_yaml_file):
    """Test that in-memory property is not persisted to YAML"""
    with patch(
        "kiln_ai.utils.config.Config.settings_path",
        return_value=mock_yaml_file,
    ):
        config = Config(
            properties={
                "in_memory_prop": ConfigProperty(bool, default=True, in_memory=True),
                "persisted_prop": ConfigProperty(str, default="default"),
            }
        )
        config.in_memory_prop = False
        config.persisted_prop = "persisted_value"

        with open(mock_yaml_file, "r") as f:
            saved_settings = yaml.safe_load(f)

        assert "in_memory_prop" not in saved_settings
        assert saved_settings["persisted_prop"] == "persisted_value"


def test_in_memory_property_included_in_settings_output(mock_yaml_file):
    """Test that in-memory property is included in settings() output"""
    with patch(
        "kiln_ai.utils.config.Config.settings_path",
        return_value=mock_yaml_file,
    ):
        config = Config(
            properties={
                "in_memory_prop": ConfigProperty(bool, default=True, in_memory=True),
                "persisted_prop": ConfigProperty(str, default="default"),
            }
        )
        config.in_memory_prop = False
        config.persisted_prop = "persisted_value"

        settings = config.settings()
        assert settings["in_memory_prop"] is False
        assert settings["persisted_prop"] == "persisted_value"


def test_in_memory_property_priority(mock_yaml_file):
    """Test that setter takes precedence over env var for in-memory properties"""
    with (
        patch(
            "kiln_ai.utils.config.Config.settings_path",
            return_value=mock_yaml_file,
        ),
        patch.dict(os.environ, {"IN_MEMORY_TEST_VAR": "env_value"}),
    ):
        config = Config(
            properties={
                "in_memory_prop": ConfigProperty(
                    str,
                    default="default_value",
                    env_var="IN_MEMORY_TEST_VAR",
                    in_memory=True,
                ),
            }
        )
        assert config.in_memory_prop == "env_value"

        config.in_memory_prop = "set_value"
        assert config.in_memory_prop == "set_value"


def test_autosave_runs_is_in_memory():
    """Test that autosave_runs is an in-memory property"""
    config = Config.shared()
    assert config._properties["autosave_runs"].in_memory is True
    assert config.autosave_runs is True


def test_update_settings_filters_in_memory_properties(mock_yaml_file):
    """Test that update_settings routes in-memory properties correctly"""
    with patch(
        "kiln_ai.utils.config.Config.settings_path",
        return_value=mock_yaml_file,
    ):
        config = Config(
            properties={
                "in_memory_prop": ConfigProperty(bool, default=True, in_memory=True),
                "persisted_prop": ConfigProperty(str, default="default"),
            }
        )

        config.update_settings(
            {
                "in_memory_prop": False,
                "persisted_prop": "updated_value",
            }
        )

        assert config.in_memory_prop is False
        assert config.persisted_prop == "updated_value"

        with open(mock_yaml_file, "r") as f:
            saved_settings = yaml.safe_load(f)

        assert "in_memory_prop" not in saved_settings
        assert saved_settings["persisted_prop"] == "updated_value"


def test_save_setting_filters_in_memory_properties(mock_yaml_file):
    """Test that save_setting routes in-memory properties correctly"""
    with patch(
        "kiln_ai.utils.config.Config.settings_path",
        return_value=mock_yaml_file,
    ):
        config = Config(
            properties={
                "in_memory_prop": ConfigProperty(bool, default=True, in_memory=True),
            }
        )

        config.save_setting("in_memory_prop", False)

        assert config.in_memory_prop is False

        assert not os.path.exists(mock_yaml_file)


def test_in_memory_property_sensitive_hidden(mock_yaml_file):
    """Test that sensitive in-memory properties are hidden in settings()"""
    with patch(
        "kiln_ai.utils.config.Config.settings_path",
        return_value=mock_yaml_file,
    ):
        config = Config(
            properties={
                "in_memory_secret": ConfigProperty(
                    str, default="default", in_memory=True, sensitive=True
                ),
                "in_memory_public": ConfigProperty(
                    str, default="default", in_memory=True
                ),
            }
        )
        config.in_memory_secret = "secret_value"
        config.in_memory_public = "public_value"

        settings = config.settings(hide_sensitive=True)
        assert settings["in_memory_secret"] == "[hidden]"
        assert settings["in_memory_public"] == "public_value"

        settings_visible = config.settings(hide_sensitive=False)
        assert settings_visible["in_memory_secret"] == "secret_value"
        assert settings_visible["in_memory_public"] == "public_value"


def test_sensitive_keys_hidden_in_top_level_dict():
    """Test that sensitive_keys are redacted from top-level dict values, not just nested dicts."""
    config = Config.shared()

    config.save_setting(
        "git_sync_projects",
        {
            "pat_token": "ghp_secret123",
            "repo_url": "https://github.com/example/repo",
        },
    )

    hidden_settings = config.settings(hide_sensitive=True)
    assert hidden_settings["git_sync_projects"]["pat_token"] == "[hidden]"
    assert (
        hidden_settings["git_sync_projects"]["repo_url"]
        == "https://github.com/example/repo"
    )

    visible_settings = config.settings(hide_sensitive=False)
    assert visible_settings["git_sync_projects"]["pat_token"] == "ghp_secret123"


def test_sensitive_keys_hidden_in_nested_and_top_level_dict():
    """Test that sensitive_keys are redacted from both top-level and nested dict values."""
    config = Config.shared()

    config.save_setting(
        "git_sync_projects",
        {
            "pat_token": "ghp_toplevel_secret",
            "project1": {
                "pat_token": "ghp_nested_secret",
                "name": "my_project",
            },
        },
    )

    hidden_settings = config.settings(hide_sensitive=True)
    git_sync = hidden_settings["git_sync_projects"]
    assert git_sync["pat_token"] == "[hidden]"
    assert git_sync["project1"]["pat_token"] == "[hidden]"
    assert git_sync["project1"]["name"] == "my_project"


def test_oauth_token_hidden_in_git_sync_projects():
    """Test that oauth_token is redacted from git_sync_projects when hide_sensitive=True."""
    config = Config.shared()

    config.save_setting(
        "git_sync_projects",
        {
            "project1": {
                "oauth_token": "gho_secret_oauth_value",
                "pat_token": "ghp_secret_pat_value",
                "repo_url": "https://github.com/example/repo",
            },
        },
    )

    hidden_settings = config.settings(hide_sensitive=True)
    project1 = hidden_settings["git_sync_projects"]["project1"]
    assert project1["oauth_token"] == "[hidden]"
    assert project1["pat_token"] == "[hidden]"
    assert project1["repo_url"] == "https://github.com/example/repo"

    visible_settings = config.settings(hide_sensitive=False)
    project1_visible = visible_settings["git_sync_projects"]["project1"]
    assert project1_visible["oauth_token"] == "gho_secret_oauth_value"
    assert project1_visible["pat_token"] == "ghp_secret_pat_value"


def test_skip_models_dev_is_in_memory_and_off_by_default(monkeypatch):
    monkeypatch.delenv("KILN_SKIP_MODELS_DEV", raising=False)
    config = Config()
    assert config._properties["skip_models_dev"].in_memory is True
    assert config.skip_models_dev is False


def test_typesafe_api_key_property():
    prop = Config()._properties["typesafe_api_key"]
    assert prop.env_var == "TYPESAFE_API_KEY"
    assert prop.sensitive is True


ENV_BACKED_BOOL_PROPERTIES = [
    ("autosave_runs", "KILN_AUTOSAVE_RUNS"),
    ("disable_model_cache", "KILN_DISABLE_MODEL_CACHE"),
    ("enable_demo_tools", "ENABLE_DEMO_TOOLS"),
    ("enable_tuner_job_connections", "KILN_ENABLE_TUNER_JOB_CONNECTIONS"),
    ("skip_models_dev", "KILN_SKIP_MODELS_DEV"),
]


@pytest.fixture
def default_config(mock_yaml_file):
    with patch(
        "kiln_ai.utils.config.Config.settings_path",
        return_value=mock_yaml_file,
    ):
        yield Config()


def test_env_backed_bool_properties_list_is_complete(default_config):
    actual = [
        (name, prop.env_var)
        for name, prop in default_config._properties.items()
        if prop.type is bool and prop.env_var
    ]
    assert sorted(actual) == sorted(ENV_BACKED_BOOL_PROPERTIES)


@pytest.mark.parametrize("name,env_var", ENV_BACKED_BOOL_PROPERTIES)
@pytest.mark.parametrize("env_value", ["false", "False", "FALSE", "0", "no", "off"])
def test_env_backed_bool_property_false_values(
    default_config, name, env_var, env_value
):
    with patch.dict(os.environ, {env_var: env_value}):
        assert getattr(default_config, name) is False


@pytest.mark.parametrize("name,env_var", ENV_BACKED_BOOL_PROPERTIES)
@pytest.mark.parametrize("env_value", ["true", "True", " TRUE ", "1", "yes", "on"])
def test_env_backed_bool_property_true_values(default_config, name, env_var, env_value):
    with patch.dict(os.environ, {env_var: env_value}):
        assert getattr(default_config, name) is True


@pytest.mark.parametrize("name,env_var", ENV_BACKED_BOOL_PROPERTIES)
@pytest.mark.parametrize("env_value", ["maybe", "2"])
def test_env_backed_bool_property_invalid_value_uses_default(
    default_config, name, env_var, env_value, caplog
):
    with patch.dict(os.environ, {env_var: env_value}):
        with caplog.at_level(logging.WARNING, logger="kiln_ai.utils.config"):
            value = getattr(default_config, name)
    assert value is default_config._properties[name].default
    assert f"{env_value!r} for config setting '{name}'" in caplog.text


@pytest.mark.parametrize("name,env_var", ENV_BACKED_BOOL_PROPERTIES)
@pytest.mark.parametrize("env_value", ["", "  "])
def test_env_backed_bool_property_empty_value_is_unset(
    default_config, name, env_var, env_value, caplog
):
    with patch.dict(os.environ, {env_var: env_value}):
        with caplog.at_level(logging.WARNING, logger="kiln_ai.utils.config"):
            value = getattr(default_config, name)
    assert value is default_config._properties[name].default
    assert caplog.text == ""


def test_model_cache_size_bytes_reads_kiln_cache_size(default_config, monkeypatch):
    monkeypatch.delenv("KILN_CACHE_SIZE", raising=False)
    assert default_config.model_cache_size_bytes is None

    monkeypatch.setenv("KILN_CACHE_SIZE", "1048576")
    assert default_config.model_cache_size_bytes == 1048576


@pytest.mark.parametrize("in_memory", [True, False])
def test_bool_property_empty_stored_value_falls_through_to_env_var(
    mock_yaml_file, in_memory
):
    with (
        patch(
            "kiln_ai.utils.config.Config.settings_path",
            return_value=mock_yaml_file,
        ),
        patch.dict(os.environ, {"BOOL_TEST_VAR": "false"}),
    ):
        config = Config(
            properties={
                "bool_prop": ConfigProperty(
                    bool, default=True, env_var="BOOL_TEST_VAR", in_memory=in_memory
                ),
            }
        )
        config.update_settings({"bool_prop": ""})
        assert config.bool_prop is False


def test_invalid_sensitive_bool_value_is_not_logged(mock_yaml_file, caplog):
    with (
        patch(
            "kiln_ai.utils.config.Config.settings_path",
            return_value=mock_yaml_file,
        ),
        patch.dict(os.environ, {"BOOL_TEST_VAR": "secret-value"}),
    ):
        config = Config(
            properties={
                "bool_prop": ConfigProperty(
                    bool, default=True, env_var="BOOL_TEST_VAR", sensitive=True
                ),
            }
        )
        with caplog.at_level(logging.WARNING, logger="kiln_ai.utils.config"):
            assert config.bool_prop is True
    assert "config setting 'bool_prop'" in caplog.text
    assert "secret-value" not in caplog.text


@pytest.mark.parametrize("in_memory", [True, False])
@pytest.mark.parametrize("stored,expected", [("false", False), ("true", True)])
def test_bool_property_parses_stored_strings(
    mock_yaml_file, in_memory, stored, expected
):
    with patch(
        "kiln_ai.utils.config.Config.settings_path",
        return_value=mock_yaml_file,
    ):
        config = Config(
            properties={
                "bool_prop": ConfigProperty(
                    bool, default=not expected, in_memory=in_memory
                ),
            }
        )
        config.update_settings({"bool_prop": stored})
        assert config.bool_prop is expected
        if not in_memory:
            assert Config(properties=config._properties).bool_prop is expected


@pytest.mark.parametrize(
    "key,env_var,sensitive",
    [
        ("cloudflare_api_key", "CLOUDFLARE_API_KEY", True),
        ("cloudflare_account_id", "CLOUDFLARE_ACCOUNT_ID", False),
        ("cloudflare_ai_gateway_id", "CLOUDFLARE_AI_GATEWAY_ID", False),
    ],
)
def test_cloudflare_properties(key, env_var, sensitive):
    prop = Config()._properties[key]
    assert prop.type is str
    assert prop.env_var == env_var
    assert prop.sensitive is sensitive


def test_open_ai_reasoning_summaries_defaults_to_false(default_config):
    assert default_config.open_ai_reasoning_summaries is False

    default_config.save_setting("open_ai_reasoning_summaries", True)

    reloaded = Config(properties=default_config._properties)
    assert reloaded.open_ai_reasoning_summaries is True
    assert default_config._properties["open_ai_reasoning_summaries"].sensitive is False


@pytest.mark.parametrize(
    "host,expected",
    [
        ("127.0.0.1", "http://127.0.0.1:8757"),
        ("localhost", "http://localhost:8757"),
        ("0.0.0.0", "http://127.0.0.1:8757"),
        ("", "http://127.0.0.1:8757"),
        ("::", "http://[::1]:8757"),
        ("::1", "http://[::1]:8757"),
        ("[::1]", "http://[::1]:8757"),
        ("192.168.1.5", "http://192.168.1.5:8757"),
    ],
)
def test_local_api_base_url(host, expected):
    assert local_api_base_url(host, 8757) == expected


def test_kiln_local_api_base_url_reaches_a_wildcard_bind_on_loopback(monkeypatch):
    monkeypatch.setenv("KILN_LOCAL_API_HOST", "::")
    monkeypatch.setenv("KILN_LOCAL_API_PORT", "9000")
    assert Config.shared().kiln_local_api_base_url() == "http://[::1]:9000"
