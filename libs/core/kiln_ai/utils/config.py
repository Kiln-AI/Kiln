import copy
import getpass
import logging
import os
import threading
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import yaml

# Configuration keys
MCP_SECRETS_KEY = "mcp_secrets"

logger = logging.getLogger(__name__)


class ConfigProperty:
    def __init__(
        self,
        type_: type,
        default: Any = None,
        env_var: Optional[str] = None,
        default_lambda: Optional[Callable[[], Any]] = None,
        sensitive: bool = False,
        sensitive_keys: Optional[List[str]] = None,
        in_memory: bool = False,
    ):
        self.type = type_
        self.default = default
        self.env_var = env_var
        self.default_lambda = default_lambda
        self.sensitive = sensitive
        self.sensitive_keys = sensitive_keys
        self.in_memory = in_memory


class Config:
    _shared_instance = None

    def __init__(self, properties: Dict[str, ConfigProperty] | None = None):
        self._properties: Dict[str, ConfigProperty] = properties or {
            "user_id": ConfigProperty(
                str,
                env_var="KILN_USER_ID",
                default_lambda=_get_user_id,
            ),
            "autosave_runs": ConfigProperty(
                bool,
                env_var="KILN_AUTOSAVE_RUNS",
                default=True,
                in_memory=True,
            ),
            "enable_tuner_job_connections": ConfigProperty(
                bool,
                env_var="KILN_ENABLE_TUNER_JOB_CONNECTIONS",
                default=False,
                in_memory=True,
            ),
            "disable_model_cache": ConfigProperty(
                bool,
                env_var="KILN_DISABLE_MODEL_CACHE",
                default=False,
                in_memory=True,
            ),
            "model_cache_size_bytes": ConfigProperty(
                int,
                env_var="KILN_CACHE_SIZE",
                default=None,
                in_memory=True,
            ),
            "open_ai_api_key": ConfigProperty(
                str,
                env_var="OPENAI_API_KEY",
                sensitive=True,
            ),
            "open_ai_reasoning_summaries": ConfigProperty(bool, default=False),
            "groq_api_key": ConfigProperty(
                str,
                env_var="GROQ_API_KEY",
                sensitive=True,
            ),
            "ollama_base_url": ConfigProperty(
                str,
                env_var="OLLAMA_BASE_URL",
            ),
            "docker_model_runner_base_url": ConfigProperty(
                str,
                env_var="DOCKER_MODEL_RUNNER_BASE_URL",
            ),
            "bedrock_access_key": ConfigProperty(
                str,
                env_var="AWS_ACCESS_KEY_ID",
                sensitive=True,
            ),
            "bedrock_secret_key": ConfigProperty(
                str,
                env_var="AWS_SECRET_ACCESS_KEY",
                sensitive=True,
            ),
            "open_router_api_key": ConfigProperty(
                str,
                env_var="OPENROUTER_API_KEY",
                sensitive=True,
            ),
            "fireworks_api_key": ConfigProperty(
                str,
                env_var="FIREWORKS_API_KEY",
                sensitive=True,
            ),
            "fireworks_account_id": ConfigProperty(
                str,
                env_var="FIREWORKS_ACCOUNT_ID",
            ),
            "cloudflare_api_key": ConfigProperty(
                str,
                env_var="CLOUDFLARE_API_KEY",
                sensitive=True,
            ),
            "cloudflare_account_id": ConfigProperty(
                str,
                env_var="CLOUDFLARE_ACCOUNT_ID",
            ),
            "cloudflare_ai_gateway_id": ConfigProperty(
                str,
                env_var="CLOUDFLARE_AI_GATEWAY_ID",
            ),
            "anthropic_api_key": ConfigProperty(
                str,
                env_var="ANTHROPIC_API_KEY",
                sensitive=True,
            ),
            "gemini_api_key": ConfigProperty(
                str,
                env_var="GEMINI_API_KEY",
                sensitive=True,
            ),
            "projects": ConfigProperty(
                list,
                default_lambda=lambda: [],
            ),
            "azure_openai_api_key": ConfigProperty(
                str,
                env_var="AZURE_OPENAI_API_KEY",
                sensitive=True,
            ),
            "azure_openai_endpoint": ConfigProperty(
                str,
                env_var="AZURE_OPENAI_ENDPOINT",
            ),
            "huggingface_api_key": ConfigProperty(
                str,
                env_var="HUGGINGFACE_API_KEY",
                sensitive=True,
            ),
            "vertex_project_id": ConfigProperty(
                str,
                env_var="VERTEX_PROJECT_ID",
            ),
            "vertex_location": ConfigProperty(
                str,
                env_var="VERTEX_LOCATION",
            ),
            "together_api_key": ConfigProperty(
                str,
                env_var="TOGETHERAI_API_KEY",
                sensitive=True,
            ),
            "wandb_api_key": ConfigProperty(
                str,
                env_var="WANDB_API_KEY",
                sensitive=True,
            ),
            "wandb_entity": ConfigProperty(
                str,
                env_var="WANDB_ENTITY",
            ),
            "siliconflow_cn_api_key": ConfigProperty(
                str,
                env_var="SILICONFLOW_CN_API_KEY",
                sensitive=True,
            ),
            "wandb_base_url": ConfigProperty(
                str,
                env_var="WANDB_BASE_URL",
            ),
            # Legacy custom models, replaced by user_model_registry below
            "custom_models": ConfigProperty(
                list,
                default_lambda=lambda: [],
            ),
            "user_model_registry": ConfigProperty(
                list,
                default_lambda=lambda: [],
            ),
            "openai_compatible_providers": ConfigProperty(
                list,
                default_lambda=lambda: [],
                sensitive_keys=["api_key"],
            ),
            "cerebras_api_key": ConfigProperty(
                str,
                env_var="CEREBRAS_API_KEY",
                sensitive=True,
            ),
            "featherless_ai_api_key": ConfigProperty(
                str,
                env_var="FEATHERLESS_AI_API_KEY",
                sensitive=True,
            ),
            "typesafe_api_key": ConfigProperty(
                str,
                env_var="TYPESAFE_API_KEY",
                sensitive=True,
            ),
            "kiln_copilot_api_key": ConfigProperty(
                str,
                env_var="KILN_COPILOT_API_KEY",
                sensitive=True,
            ),
            "enable_demo_tools": ConfigProperty(
                bool,
                env_var="ENABLE_DEMO_TOOLS",
                default=False,
            ),
            "kiln_local_api_host": ConfigProperty(
                str,
                env_var="KILN_LOCAL_API_HOST",
                default="127.0.0.1",
                in_memory=True,
            ),
            "kiln_local_api_port": ConfigProperty(
                int,
                env_var="KILN_LOCAL_API_PORT",
                default=8757,
                in_memory=True,
            ),
            # Turns off the models.dev load of the model info endpoints.
            "skip_models_dev": ConfigProperty(
                bool,
                env_var="KILN_SKIP_MODELS_DEV",
                default=False,
                in_memory=True,
            ),
            # Allow the user to set the path to lookup MCP server commands, like npx.
            "custom_mcp_path": ConfigProperty(
                str,
                env_var="CUSTOM_MCP_PATH",
            ),
            # Allow the user to set secrets for MCP servers, the key is mcp_server_id::key_name
            MCP_SECRETS_KEY: ConfigProperty(
                dict[str, str],
                sensitive=True,
            ),
            "git_sync_projects": ConfigProperty(
                dict,
                default_lambda=lambda: {},
                sensitive_keys=["pat_token", "oauth_token"],
            ),
            # has the user indicated it's for personal or work use?
            "user_type": ConfigProperty(
                str,  # "personal" or "work"
            ),
            # if the user has provided their work contact
            "work_use_contact": ConfigProperty(
                str,
            ),
            # if the user has provided their personal contact
            "personal_use_contact": ConfigProperty(
                str,
            ),
        }
        self._lock = threading.Lock()
        self._in_memory_settings: Dict[str, Any] = {}
        self._settings = self.load_settings()

    @classmethod
    def shared(cls):
        if cls._shared_instance is None:
            cls._shared_instance = cls()
        return cls._shared_instance

    # Get a value, mockable for testing
    def get_value(self, name: str) -> Any:
        try:
            return self.__getattr__(name)
        except AttributeError:
            return None

    def kiln_local_api_base_url(self) -> str:
        return local_api_base_url(self.kiln_local_api_host, self.kiln_local_api_port)

    def __getattr__(self, name: str) -> Any:
        if name == "_properties":
            return super().__getattribute__("_properties")
        if name not in self._properties:
            return super().__getattribute__(name)

        property_config = self._properties[name]

        stored = (
            self._in_memory_settings if property_config.in_memory else self._settings
        )
        if name in stored:
            value = stored[name]
            if value is None:
                return None
            if not _is_unset(property_config, value):
                return self._convert(name, property_config, value)

        # Check environment variable
        if property_config.env_var and property_config.env_var in os.environ:
            value = os.environ[property_config.env_var]
            if not _is_unset(property_config, value):
                return self._convert(name, property_config, value)

        value = _raw_default(property_config)
        return None if value is None else self._convert(name, property_config, value)

    def _convert(self, name: str, property_config: ConfigProperty, value: Any) -> Any:
        if property_config.type is not bool:
            return property_config.type(value)
        parsed = _parse_bool(value)
        if parsed is not None:
            return parsed
        shown_value = "[hidden]" if property_config.sensitive else repr(value)
        logger.warning(
            "Invalid boolean value %s for config setting '%s'. Expected one of: %s. "
            "Using the default value.",
            shown_value,
            name,
            ", ".join(sorted(_TRUE_STRINGS | _FALSE_STRINGS)),
        )
        default = _raw_default(property_config)
        return None if default is None else _parse_bool(default)

    def __setattr__(self, name, value):
        if name in ("_properties", "_settings", "_lock", "_in_memory_settings"):
            super().__setattr__(name, value)
        elif name in self._properties:
            if self._properties[name].in_memory:
                with self._lock:
                    self._in_memory_settings[name] = value
            else:
                self.update_settings({name: value})
        else:
            raise AttributeError(f"Config has no attribute '{name}'")

    @classmethod
    def settings_dir(cls, create=True) -> str:
        settings_dir = os.path.join(Path.home(), ".kiln_ai")
        if create:
            os.makedirs(settings_dir, exist_ok=True)
        return settings_dir

    @classmethod
    def settings_path(cls, create=True) -> str:
        settings_dir = cls.settings_dir(create)
        return os.path.join(settings_dir, "settings.yaml")

    @classmethod
    def load_settings(cls):
        if not os.path.isfile(cls.settings_path(create=False)):
            return {}
        with open(cls.settings_path(), "r") as f:
            settings = yaml.safe_load(f.read()) or {}
        return settings

    def settings(self, hide_sensitive=False) -> Dict[str, Any]:
        with self._lock:
            filtered_disk = {
                k: v
                for k, v in self._settings.items()
                if k not in self._properties or not self._properties[k].in_memory
            }
            combined = {**filtered_disk, **self._in_memory_settings}

        if not hide_sensitive:
            return combined

        settings = {
            k: "[hidden]"
            if k in self._properties and self._properties[k].sensitive
            else copy.deepcopy(v)
            for k, v in combined.items()
        }
        # Hide sensitive keys in nested structures (lists of dicts, or dicts of dicts)
        for key, value in settings.items():
            if key in self._properties and self._properties[key].sensitive_keys:
                sensitive_keys = self._properties[key].sensitive_keys or []
                for sensitive_key in sensitive_keys:
                    if isinstance(value, list):
                        for item in value:
                            if isinstance(item, dict) and sensitive_key in item:
                                item[sensitive_key] = "[hidden]"
                    elif isinstance(value, dict):
                        if sensitive_key in value:
                            value[sensitive_key] = "[hidden]"
                        for item in value.values():
                            if isinstance(item, dict) and sensitive_key in item:
                                item[sensitive_key] = "[hidden]"

        return settings

    def save_setting(self, name: str, value: Any):
        self.update_settings({name: value})

    def update_settings(self, new_settings: Dict[str, Any]):
        with self._lock:
            in_memory_updates = {
                k: v
                for k, v in new_settings.items()
                if k in self._properties and self._properties[k].in_memory
            }
            disk_updates = {
                k: v
                for k, v in new_settings.items()
                if k not in self._properties or not self._properties[k].in_memory
            }

            if in_memory_updates:
                self._in_memory_settings.update(in_memory_updates)

            if disk_updates:
                # Fresh load to avoid clobbering changes from other instances
                current_settings = self.load_settings()
                current_settings.update(disk_updates)
                # remove None values
                current_settings = {
                    k: v for k, v in current_settings.items() if v is not None
                }
                with open(self.settings_path(), "w") as f:
                    yaml.dump(current_settings, f)
                self._settings = current_settings


_TRUE_STRINGS = {"true", "1", "yes", "on"}
_FALSE_STRINGS = {"false", "0", "no", "off"}


def local_api_base_url(host: str, port: int) -> str:
    """The URL a process on this machine uses to call a Kiln server bound to
    `host` and `port`.

    A wildcard bind is reached on loopback: `::` on `::1`, because an IPv6-only
    socket does not accept IPv4. IPv6 addresses are written in brackets.
    """
    host = host.strip("[]")
    if host in ("", "0.0.0.0"):
        host = "127.0.0.1"
    elif host == "::":
        host = "::1"
    if ":" in host:
        host = f"[{host}]"
    return f"http://{host}:{port}"


def _raw_default(property_config: ConfigProperty) -> Any:
    if property_config.default_lambda:
        return property_config.default_lambda()
    return property_config.default


def _parse_bool(value: Any) -> bool | None:
    """Parse a bool config value. Returns None for an unrecognized string."""
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in _TRUE_STRINGS:
            return True
        if normalized in _FALSE_STRINGS:
            return False
        return None
    return bool(value)


def _is_unset(property_config: ConfigProperty, value: Any) -> bool:
    """An empty string for a bool setting means the setting is not set."""
    return property_config.type is bool and isinstance(value, str) and not value.strip()


def _get_user_id():
    try:
        return getpass.getuser() or "unknown_user"
    except Exception:
        return "unknown_user"
