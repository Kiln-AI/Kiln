from os import getenv
from unittest.mock import Mock, patch

import pytest

from kiln_ai import datamodel
from kiln_ai.adapters.adapter_registry import (
    adapter_for_task,
    litellm_core_provider_config,
    load_skills_for_task,
    validate_openenv_tool_ids,
    validate_run_config_openenv_tools,
    validate_run_config_tool_names,
)
from kiln_ai.adapters.ml_model_list import (
    KilnModelProvider,
    ModelAdapterId,
    ModelProviderName,
)
from kiln_ai.adapters.model_adapters.base_adapter import AdapterConfig
from kiln_ai.adapters.model_adapters.jev_adapter import JevAdapter
from kiln_ai.adapters.model_adapters.litellm_adapter import (
    LiteLlmAdapter,
    LiteLlmConfig,
)
from kiln_ai.adapters.model_adapters.mcp_adapter import MCPAdapter
from kiln_ai.adapters.provider_tools import (
    Config,
    LiteLlmCoreConfig,
    lite_llm_core_config_for_provider,
)
from kiln_ai.adapters.user_model_entry import UserModelEntry
from kiln_ai.datamodel.code_tool import CodeTool
from kiln_ai.datamodel.datamodel_enums import StructuredOutputMode
from kiln_ai.datamodel.openenv import OpenEnvServer
from kiln_ai.datamodel.run_config import (
    KilnAgentRunConfigProperties,
    McpRunConfigProperties,
    MCPToolReference,
    ToolsRunConfig,
)
from kiln_ai.datamodel.skill import Skill
from kiln_ai.datamodel.tool_id import build_openenv_tool_id
from kiln_ai.tools.tool_registry import tool_from_id


@pytest.fixture
def mock_config():
    with patch("kiln_ai.adapters.provider_tools.Config") as mock:
        mock.shared.return_value.open_ai_api_key = "test-openai-key"
        mock.shared.return_value.open_router_api_key = "test-openrouter-key"
        mock.shared.return_value.groq_api_key = "test-groq-key"
        mock.shared.return_value.bedrock_access_key = "test-bedrock-access-key"
        mock.shared.return_value.bedrock_secret_key = "test-bedrock-secret-key"
        mock.shared.return_value.huggingface_api_key = "test-huggingface-key"
        mock.shared.return_value.ollama_base_url = "http://localhost:11434/v1"
        mock.shared.return_value.fireworks_api_key = "test-fireworks-key"
        mock.shared.return_value.anthropic_api_key = "test-anthropic-key"
        mock.shared.return_value.gemini_api_key = "test-gemini-key"
        mock.shared.return_value.vertex_project_id = "test-vertex-project-id"
        mock.shared.return_value.vertex_location = "test-vertex-location"
        mock.shared.return_value.together_api_key = "test-together-key"
        mock.shared.return_value.azure_openai_api_key = "test-azure-openai-key"
        mock.shared.return_value.azure_openai_endpoint = (
            "https://test-azure-openai-endpoint.com/v1"
        )
        mock.shared.return_value.siliconflow_cn_api_key = "test-siliconflow-key"
        mock.shared.return_value.featherless_ai_api_key = "test-featherless-key"
        mock.shared.return_value.typesafe_api_key = "test-typesafe-key"
        mock.shared.return_value.cloudflare_api_key = "test-cloudflare-key"
        mock.shared.return_value.cloudflare_account_id = "test-cloudflare-account"
        mock.shared.return_value.cloudflare_ai_gateway_id = None
        mock.shared.return_value.docker_model_runner_base_url = (
            "http://localhost:12434/engines/llama.cpp"
        )
        yield mock


@pytest.fixture
def basic_task():
    return datamodel.Task(
        task_id="test-task",
        task_type="test",
        input_text="test input",
        name="test-task",
        instruction="test-task",
    )


def test_openai_adapter_creation(mock_config, basic_task):
    with patch(
        "kiln_ai.adapters.adapter_registry.lite_llm_core_config_for_provider"
    ) as mock_lite_llm_core_config_for_provider:
        mock_lite_llm_core_config = LiteLlmCoreConfig(
            additional_body_options={"api_key": "test-openai-key"},
        )
        mock_lite_llm_core_config_for_provider.return_value = mock_lite_llm_core_config

        adapter = adapter_for_task(
            kiln_task=basic_task,
            run_config_properties=KilnAgentRunConfigProperties(
                model_name="gpt-4",
                model_provider_name=ModelProviderName.openai,
                prompt_id="simple_prompt_builder",
                structured_output_mode="json_schema",
            ),
        )

        # Verify the connection details were accessed (not openai_compatible bypass)
        mock_lite_llm_core_config_for_provider.assert_called_once_with(
            ModelProviderName.openai, None
        )

        # Verify adapter configuration
        assert isinstance(adapter, LiteLlmAdapter)
        assert adapter.config.run_config_properties.model_name == "gpt-4"
        assert adapter.config.base_url == mock_lite_llm_core_config.base_url
        assert (
            adapter.config.default_headers == mock_lite_llm_core_config.default_headers
        )
        assert (
            adapter.config.additional_body_options
            == mock_lite_llm_core_config.additional_body_options
        )
        assert (
            adapter.config.run_config_properties.model_provider_name
            == ModelProviderName.openai
        )
        assert adapter.config.base_url is None
        assert adapter.config.default_headers is None


def test_openrouter_adapter_creation(mock_config, basic_task):
    with patch(
        "kiln_ai.adapters.adapter_registry.lite_llm_core_config_for_provider"
    ) as mock_lite_llm_core_config_for_provider:
        mock_lite_llm_core_config = LiteLlmCoreConfig(
            additional_body_options={"api_key": "test-openrouter-key"},
            base_url="https://openrouter.ai/api/v1",
            default_headers={
                "HTTP-Referer": "https://kiln.tech/openrouter",
                "X-Title": "KilnAI",
            },
        )
        mock_lite_llm_core_config_for_provider.return_value = mock_lite_llm_core_config

        adapter = adapter_for_task(
            kiln_task=basic_task,
            run_config_properties=KilnAgentRunConfigProperties(
                model_name="anthropic/claude-3-opus",
                model_provider_name=ModelProviderName.openrouter,
                prompt_id="simple_prompt_builder",
                structured_output_mode="json_schema",
            ),
        )

        # Verify the connection details were accessed (not openai_compatible bypass)
        mock_lite_llm_core_config_for_provider.assert_called_once_with(
            ModelProviderName.openrouter, None
        )

        # Verify adapter configuration including complex auth (headers + base_url)
        assert isinstance(adapter, LiteLlmAdapter)
        assert (
            adapter.config.run_config_properties.model_name == "anthropic/claude-3-opus"
        )
        assert adapter.config.additional_body_options == {
            "api_key": "test-openrouter-key"
        }
        assert adapter.config.base_url == "https://openrouter.ai/api/v1"
        assert adapter.config.default_headers == {
            "HTTP-Referer": "https://kiln.tech/openrouter",
            "X-Title": "KilnAI",
        }
        assert (
            adapter.config.run_config_properties.model_provider_name
            == ModelProviderName.openrouter
        )
    assert adapter.config.default_headers == {
        "HTTP-Referer": "https://kiln.tech/openrouter",
        "X-Title": "KilnAI",
    }


def test_siliconflow_adapter_creation(mock_config, basic_task):
    adapter = adapter_for_task(
        kiln_task=basic_task,
        run_config_properties=KilnAgentRunConfigProperties(
            model_name="deepseek-ai/DeepSeek-R1-Distill-Qwen-32B",
            model_provider_name=ModelProviderName.siliconflow_cn,
            prompt_id="simple_prompt_builder",
            structured_output_mode="json_schema",
        ),
    )

    assert isinstance(adapter, LiteLlmAdapter)
    assert (
        adapter.config.run_config_properties.model_name
        == "deepseek-ai/DeepSeek-R1-Distill-Qwen-32B"
    )
    assert adapter.config.additional_body_options == {"api_key": "test-siliconflow-key"}
    assert (
        adapter.config.run_config_properties.model_provider_name
        == ModelProviderName.siliconflow_cn
    )
    assert adapter.config.default_headers == {
        "HTTP-Referer": "https://kiln.tech/siliconflow",
        "X-Title": "KilnAI",
    }


@pytest.mark.parametrize(
    "gateway_id,expected_headers",
    [
        (None, None),
        ("my-gateway", {"cf-aig-gateway-id": "my-gateway"}),
    ],
)
def test_cloudflare_adapter_creation(
    mock_config, basic_task, gateway_id, expected_headers
):
    mock_config.shared.return_value.cloudflare_ai_gateway_id = gateway_id

    adapter = adapter_for_task(
        kiln_task=basic_task,
        run_config_properties=KilnAgentRunConfigProperties(
            model_name="@cf/zai-org/glm-5.3",
            model_provider_name=ModelProviderName.cloudflare,
            prompt_id="simple_prompt_builder",
            structured_output_mode="json_schema",
        ),
    )

    assert isinstance(adapter, LiteLlmAdapter)
    assert (
        adapter.config.base_url
        == "https://api.cloudflare.com/client/v4/accounts/test-cloudflare-account/ai/v1"
    )
    assert adapter.config.default_headers == expected_headers
    assert adapter.config.additional_body_options == {"api_key": "test-cloudflare-key"}


def test_featherless_adapter_creation(mock_config, basic_task):
    adapter = adapter_for_task(
        kiln_task=basic_task,
        run_config_properties=KilnAgentRunConfigProperties(
            model_name="zai-org/GLM-5.2",
            model_provider_name=ModelProviderName.featherless_ai,
            prompt_id="simple_prompt_builder",
            structured_output_mode="json_instructions",
        ),
    )

    assert isinstance(adapter, LiteLlmAdapter)
    assert adapter.config.run_config_properties.model_name == "zai-org/GLM-5.2"
    assert adapter.config.additional_body_options == {"api_key": "test-featherless-key"}
    assert (
        adapter.config.run_config_properties.model_provider_name
        == ModelProviderName.featherless_ai
    )
    assert adapter.config.default_headers == {
        "HTTP-Referer": "https://kiln.tech/featherless",
        "X-Title": "KilnAI",
    }
    # Featherless uses LiteLLM's native provider, not a custom base URL
    assert adapter.config.base_url is None


@pytest.mark.parametrize(
    "provider",
    [
        ModelProviderName.groq,
        ModelProviderName.amazon_bedrock,
        ModelProviderName.ollama,
        ModelProviderName.fireworks_ai,
        ModelProviderName.anthropic,
        ModelProviderName.gemini_api,
        ModelProviderName.vertex,
        ModelProviderName.together_ai,
        ModelProviderName.azure_openai,
        ModelProviderName.huggingface,
        ModelProviderName.openrouter,
    ],
)
def test_openai_compatible_adapter_creation(mock_config, basic_task, provider):
    adapter = adapter_for_task(
        kiln_task=basic_task,
        run_config_properties=KilnAgentRunConfigProperties(
            model_name="test-model",
            model_provider_name=provider,
            prompt_id="simple_prompt_builder",
            structured_output_mode="json_schema",
        ),
    )

    assert isinstance(adapter, LiteLlmAdapter)
    assert adapter.run_config.model_name == "test-model"


# We should run for all cases
def test_custom_prompt_builder(mock_config, basic_task):
    adapter = adapter_for_task(
        kiln_task=basic_task,
        run_config_properties=KilnAgentRunConfigProperties(
            model_name="gpt-4",
            model_provider_name=ModelProviderName.openai,
            prompt_id="simple_chain_of_thought_prompt_builder",
            structured_output_mode="json_schema",
        ),
    )

    assert adapter.run_config.prompt_id == "simple_chain_of_thought_prompt_builder"


# We should run for all cases
def test_tags_passed_through(mock_config, basic_task):
    tags = ["test-tag-1", "test-tag-2"]
    adapter = adapter_for_task(
        kiln_task=basic_task,
        run_config_properties=KilnAgentRunConfigProperties(
            model_name="gpt-4",
            model_provider_name=ModelProviderName.openai,
            prompt_id="simple_prompt_builder",
            structured_output_mode="json_schema",
        ),
        base_adapter_config=AdapterConfig(
            default_tags=tags,
        ),
    )

    assert adapter.base_adapter_config.default_tags == tags


def test_invalid_provider(mock_config, basic_task):
    with pytest.raises(ValueError, match="Input should be"):
        adapter_for_task(
            kiln_task=basic_task,
            run_config_properties=KilnAgentRunConfigProperties(
                model_name="test-model",
                model_provider_name="invalid",
                prompt_id="simple_prompt_builder",
                structured_output_mode="json_schema",
            ),
        )


def test_openai_compatible_adapter(basic_task):
    # patch Config.shared().openai_compatible_providers
    with patch("kiln_ai.adapters.provider_tools.Config.shared") as mock_config_shared:
        mock_config_shared.return_value.openai_compatible_providers = [
            {
                "name": "some-provider",
                "base_url": "https://test.com/v1",
                "api_key": "test-key",
            }
        ]

        adapter = adapter_for_task(
            kiln_task=basic_task,
            run_config_properties=KilnAgentRunConfigProperties(
                model_name="some-provider::test-model",
                model_provider_name=ModelProviderName.openai_compatible,
                prompt_id="simple_prompt_builder",
                structured_output_mode="json_schema",
            ),
        )

        assert isinstance(adapter, LiteLlmAdapter)
        assert adapter.config.additional_body_options == {"api_key": "test-key"}
        assert adapter.config.base_url == "https://test.com/v1"
        # The full slug is preserved on the run config so it can be persisted and rehydrated.
        # The bare model id is only stripped at the litellm boundary (see lite_llm_provider_model).
        assert (
            adapter.config.run_config_properties.model_name
            == "some-provider::test-model"
        )
        assert (
            adapter.config.run_config_properties.model_provider_name
            == "openai_compatible"
        )
        assert adapter.model_provider().model_id == "test-model"
        assert adapter.config.run_config_properties.prompt_id == "simple_prompt_builder"
        assert (
            adapter.config.run_config_properties.structured_output_mode == "json_schema"
        )


def test_openai_compatible_adapter_preserves_model_name_for_rehydration(basic_task):
    """Regression: building an adapter must not strip the legacy "{provider}::{model_id}"
    prefix off run_config.model_name. _properties_for_task_output writes that name to
    disk; if it's stripped, repair (and any other rehydration path) re-reads a name
    without "::" and crashes splitting it again. See: openai/gpt-oss-safeguard-20b repair bug.
    """
    with patch("kiln_ai.adapters.provider_tools.Config.shared") as mock_config_shared:
        mock_config_shared.return_value.openai_compatible_providers = [
            {
                "name": "vllm local",
                "base_url": "http://localhost:8000/v1",
                "api_key": "",
            }
        ]

        original_run_config = KilnAgentRunConfigProperties(
            model_name="vllm local::openai/gpt-oss-safeguard-20b",
            model_provider_name=ModelProviderName.openai_compatible,
            prompt_id="simple_prompt_builder",
            structured_output_mode="json_schema",
        )

        adapter = adapter_for_task(
            kiln_task=basic_task,
            run_config_properties=original_run_config,
        )

        assert isinstance(adapter, LiteLlmAdapter)
        # The slug round-trips intact on the run config that gets persisted.
        assert (
            adapter.config.run_config_properties.model_name
            == "vllm local::openai/gpt-oss-safeguard-20b"
        )
        # Litellm sees the bare model id (no "::").
        assert adapter.model_provider().model_id == "openai/gpt-oss-safeguard-20b"

        # Simulate the repair flow: rebuild the adapter from the (now-correctly persisted)
        # run config. This used to raise "Invalid openai compatible model ID: ..." because
        # the first call had stripped the prefix.
        rehydrated = adapter_for_task(
            kiln_task=basic_task,
            run_config_properties=adapter.config.run_config_properties.model_copy(
                deep=True
            ),
        )
        assert isinstance(rehydrated, LiteLlmAdapter)
        assert rehydrated.config.base_url == "http://localhost:8000/v1"


def test_custom_openai_compatible_provider(mock_config, basic_task):
    adapter = adapter_for_task(
        kiln_task=basic_task,
        run_config_properties=KilnAgentRunConfigProperties(
            model_name="openai::test-model",
            model_provider_name=ModelProviderName.kiln_custom_registry,
            prompt_id="simple_prompt_builder",
            structured_output_mode="json_schema",
        ),
    )

    assert isinstance(adapter, LiteLlmAdapter)
    assert adapter.config.run_config_properties.model_name == "openai::test-model"
    assert adapter.config.additional_body_options == {"api_key": "test-openai-key"}
    assert adapter.config.base_url is None  # openai is none
    assert (
        adapter.config.run_config_properties.model_provider_name
        == ModelProviderName.kiln_custom_registry
    )


@pytest.fixture
def mock_lite_llm_core_config_for_provider():
    """Mock lite_llm_core_config_for_provider to return predictable auth details."""
    with patch(
        "kiln_ai.adapters.adapter_registry.lite_llm_core_config_for_provider"
    ) as mock:
        yield mock


@pytest.fixture
def mock_litellm_model_entry():
    """Resolve the routing lookup to a model entry that uses the LiteLLM adapter."""
    with patch("kiln_ai.adapters.adapter_registry.kiln_model_provider_from") as mock:
        mock.return_value = KilnModelProvider(name=ModelProviderName.openai)
        yield mock


def test_adapter_for_task_core_provider_mapping(
    mock_lite_llm_core_config_for_provider, mock_litellm_model_entry, basic_task
):
    """Test adapter_for_task correctly maps virtual providers to core providers."""
    # Mock auth details for the underlying provider
    mock_lite_llm_core_config = LiteLlmCoreConfig(
        additional_body_options={"api_key": "test-openai-key"},
    )
    mock_lite_llm_core_config_for_provider.return_value = mock_lite_llm_core_config

    # Use a virtual provider that should map to openai
    with patch("kiln_ai.adapters.adapter_registry.core_provider") as mock_core_provider:
        mock_core_provider.return_value = ModelProviderName.openai

        adapter = adapter_for_task(
            kiln_task=basic_task,
            run_config_properties=KilnAgentRunConfigProperties(
                model_name="fake-gpt",
                model_provider_name=ModelProviderName.kiln_fine_tune,
                prompt_id="simple_prompt_builder",
                structured_output_mode="json_schema",
            ),
        )

        # Verify core_provider was called to map virtual to actual provider
        mock_core_provider.assert_called_once_with(
            "fake-gpt", ModelProviderName.kiln_fine_tune
        )

        # Verify auth was fetched for the mapped core provider
        mock_lite_llm_core_config_for_provider.assert_called_once_with(
            ModelProviderName.openai, None
        )

        # Verify adapter is created correctly
        assert isinstance(adapter, LiteLlmAdapter)
        assert (
            adapter.config.additional_body_options
            == mock_lite_llm_core_config.additional_body_options
        )
        assert adapter.config.base_url == mock_lite_llm_core_config.base_url
        assert (
            adapter.config.default_headers == mock_lite_llm_core_config.default_headers
        )


def test_adapter_for_task_preserves_run_config_properties(
    mock_lite_llm_core_config_for_provider, mock_litellm_model_entry, basic_task
):
    """Test adapter_for_task preserves all run config properties correctly."""
    mock_lite_llm_core_config = LiteLlmCoreConfig(
        additional_body_options={"api_key": "test-key"},
    )
    mock_lite_llm_core_config_for_provider.return_value = mock_lite_llm_core_config

    run_config_props = KilnAgentRunConfigProperties(
        model_name="gpt-4",
        model_provider_name=ModelProviderName.openai,
        prompt_id="simple_prompt_builder",
        structured_output_mode="function_calling",
        temperature=0.7,
        top_p=0.9,
    )

    adapter = adapter_for_task(
        kiln_task=basic_task,
        run_config_properties=run_config_props,
    )

    # Verify all run config properties are preserved
    assert adapter.config.run_config_properties.model_name == "gpt-4"
    assert (
        adapter.config.run_config_properties.model_provider_name
        == ModelProviderName.openai
    )
    assert adapter.config.run_config_properties.prompt_id == "simple_prompt_builder"
    assert (
        adapter.config.run_config_properties.structured_output_mode
        == "function_calling"
    )
    assert adapter.config.run_config_properties.temperature == 0.7
    assert adapter.config.run_config_properties.top_p == 0.9


def test_adapter_for_task_with_base_adapter_config(
    mock_lite_llm_core_config_for_provider, mock_litellm_model_entry, basic_task
):
    """Test adapter_for_task correctly passes through base_adapter_config."""
    mock_lite_llm_core_config = LiteLlmCoreConfig(
        additional_body_options={"api_key": "test-key"},
    )
    mock_lite_llm_core_config_for_provider.return_value = mock_lite_llm_core_config

    base_config = AdapterConfig(
        allow_saving=False,
        top_logprobs=5,
        default_tags=["test-tag-1", "test-tag-2"],
    )

    adapter = adapter_for_task(
        kiln_task=basic_task,
        run_config_properties=KilnAgentRunConfigProperties(
            model_name="gpt-4",
            model_provider_name=ModelProviderName.openai,
            prompt_id="simple_prompt_builder",
            structured_output_mode="json_schema",
        ),
        base_adapter_config=base_config,
    )

    # Verify base adapter config is preserved
    assert adapter.base_adapter_config == base_config
    assert adapter.base_adapter_config.allow_saving is False
    assert adapter.base_adapter_config.top_logprobs == 5
    assert adapter.base_adapter_config.default_tags == ["test-tag-1", "test-tag-2"]


@pytest.fixture
def comprehensive_mock_config():
    """Mock all config values for comprehensive testing."""
    config_instance = Mock()

    # Set up all config values that the original switch used
    config_instance.open_router_api_key = "test-openrouter-key"
    config_instance.open_ai_api_key = "test-openai-key"
    config_instance.open_ai_reasoning_summaries = False
    config_instance.groq_api_key = "test-groq-key"
    config_instance.bedrock_access_key = "test-aws-access-key"
    config_instance.bedrock_secret_key = "test-aws-secret-key"
    config_instance.ollama_base_url = "http://test-ollama:11434"
    config_instance.fireworks_api_key = "test-fireworks-key"
    config_instance.anthropic_api_key = "test-anthropic-key"
    config_instance.gemini_api_key = "test-gemini-key"
    config_instance.vertex_project_id = "test-vertex-project"
    config_instance.vertex_location = "us-central1"
    config_instance.together_api_key = "test-together-key"
    config_instance.azure_openai_api_key = "test-azure-key"
    config_instance.azure_openai_endpoint = "https://test.openai.azure.com"
    config_instance.huggingface_api_key = "test-hf-key"

    # Mock both import locations - the refactored code uses provider_tools.Config
    # and the original switch recreation uses local Config import
    with (
        patch("kiln_ai.adapters.provider_tools.Config") as provider_tools_mock,
        patch("kiln_ai.adapters.test_adapter_registry.Config") as test_mock,
    ):
        provider_tools_mock.shared.return_value = config_instance
        test_mock.shared.return_value = config_instance

        yield provider_tools_mock


def create_config_declarative(
    provider_name: ModelProviderName,
    run_config_properties: KilnAgentRunConfigProperties,
) -> LiteLlmConfig:
    """Regression test, but also easier to verify the config is what we expect for each provider."""
    match provider_name:
        case ModelProviderName.openrouter:
            return LiteLlmConfig(
                run_config_properties=run_config_properties,
                base_url=getenv("OPENROUTER_BASE_URL")
                or "https://openrouter.ai/api/v1",
                default_headers={
                    "HTTP-Referer": "https://kiln.tech/openrouter",
                    "X-Title": "KilnAI",
                },
                additional_body_options={
                    "api_key": Config.shared().open_router_api_key,
                },
            )
        case ModelProviderName.openai:
            return LiteLlmConfig(
                run_config_properties=run_config_properties,
                additional_body_options={
                    "api_key": Config.shared().open_ai_api_key,
                },
            )
        case ModelProviderName.groq:
            return LiteLlmConfig(
                run_config_properties=run_config_properties,
                additional_body_options={
                    "api_key": Config.shared().groq_api_key,
                },
            )
        case ModelProviderName.amazon_bedrock:
            return LiteLlmConfig(
                run_config_properties=run_config_properties,
                additional_body_options={
                    "aws_access_key_id": Config.shared().bedrock_access_key,
                    "aws_secret_access_key": Config.shared().bedrock_secret_key,
                    "aws_region_name": "us-west-2",
                },
            )
        case ModelProviderName.ollama:
            ollama_base_url = (
                Config.shared().ollama_base_url or "http://localhost:11434"
            )
            return LiteLlmConfig(
                run_config_properties=run_config_properties,
                base_url=ollama_base_url + "/v1",
                additional_body_options={
                    "api_key": "NA",
                },
            )
        case ModelProviderName.fireworks_ai:
            return LiteLlmConfig(
                run_config_properties=run_config_properties,
                additional_body_options={
                    "api_key": Config.shared().fireworks_api_key,
                },
            )
        case ModelProviderName.anthropic:
            return LiteLlmConfig(
                run_config_properties=run_config_properties,
                additional_body_options={
                    "api_key": Config.shared().anthropic_api_key,
                },
            )
        case ModelProviderName.gemini_api:
            return LiteLlmConfig(
                run_config_properties=run_config_properties,
                additional_body_options={
                    "api_key": Config.shared().gemini_api_key,
                },
            )
        case ModelProviderName.vertex:
            return LiteLlmConfig(
                run_config_properties=run_config_properties,
                additional_body_options={
                    "vertex_project": Config.shared().vertex_project_id,
                    "vertex_location": Config.shared().vertex_location,
                },
            )
        case ModelProviderName.together_ai:
            return LiteLlmConfig(
                run_config_properties=run_config_properties,
                additional_body_options={
                    "api_key": Config.shared().together_api_key,
                },
            )
        case ModelProviderName.azure_openai:
            return LiteLlmConfig(
                base_url=Config.shared().azure_openai_endpoint,
                run_config_properties=run_config_properties,
                additional_body_options={
                    "api_key": Config.shared().azure_openai_api_key,
                    "api_version": "2025-02-01-preview",
                },
            )
        case ModelProviderName.huggingface:
            return LiteLlmConfig(
                run_config_properties=run_config_properties,
                additional_body_options={
                    "api_key": Config.shared().huggingface_api_key,
                },
            )
        case _:
            raise ValueError(f"Test setup error: unsupported provider {provider_name}")


@pytest.mark.parametrize(
    "provider_name,model_name",
    [
        (ModelProviderName.openrouter, "anthropic/claude-3-opus"),
        (ModelProviderName.openai, "gpt-4"),
        (ModelProviderName.groq, "llama3-8b-8192"),
        (ModelProviderName.amazon_bedrock, "anthropic.claude-3-opus-20240229-v1:0"),
        (ModelProviderName.ollama, "llama3.2"),
        (
            ModelProviderName.fireworks_ai,
            "accounts/fireworks/models/llama-v3p1-8b-instruct",
        ),
        (ModelProviderName.anthropic, "claude-3-opus-20240229"),
        (ModelProviderName.gemini_api, "gemini-1.5-pro"),
        (ModelProviderName.vertex, "gemini-1.5-pro"),
        (ModelProviderName.together_ai, "meta-llama/Llama-3.2-3B-Instruct-Turbo"),
        (ModelProviderName.azure_openai, "gpt-4"),
        (ModelProviderName.huggingface, "microsoft/DialoGPT-medium"),
    ],
)
def test_adapter_for_task_matches_original_switch(
    comprehensive_mock_config, basic_task, provider_name, model_name
):
    """
    Regression test: Verify refactored adapter_for_task produces identical results
    to the original switch statement for all providers.
    """
    # Standard run config properties for testing
    run_config_props = KilnAgentRunConfigProperties(
        model_name=model_name,
        model_provider_name=provider_name,
        prompt_id="simple_prompt_builder",
        structured_output_mode="json_schema",
    )

    # Get the adapter from the new refactored function
    adapter = adapter_for_task(
        kiln_task=basic_task,
        run_config_properties=run_config_props,
    )

    # Create what the original switch would have produced
    expected_config = create_config_declarative(provider_name, run_config_props)

    # Compare the configurations field by field
    actual_config = adapter.config

    assert actual_config.run_config_properties == expected_config.run_config_properties
    assert actual_config.base_url == expected_config.base_url
    assert actual_config.default_headers == expected_config.default_headers
    assert (
        actual_config.additional_body_options == expected_config.additional_body_options
    )


@patch.dict(
    "os.environ", {"OPENROUTER_BASE_URL": "https://custom-openrouter.example.com"}
)
def test_adapter_for_task_matches_original_switch_openrouter_env_var(
    comprehensive_mock_config, basic_task
):
    """
    Test that OpenRouter respects the OPENROUTER_BASE_URL environment variable
    exactly like the original switch statement did.
    """
    run_config_props = KilnAgentRunConfigProperties(
        model_name="anthropic/claude-3-opus",
        model_provider_name=ModelProviderName.openrouter,
        prompt_id="simple_prompt_builder",
        structured_output_mode="json_schema",
    )

    # Get adapter from refactored function
    adapter = adapter_for_task(
        kiln_task=basic_task,
        run_config_properties=run_config_props,
    )

    # Create what original switch would have produced
    expected_config = create_config_declarative(
        ModelProviderName.openrouter, run_config_props
    )

    # Both should use the custom environment variable
    assert adapter.config.base_url == "https://custom-openrouter.example.com"
    assert adapter.config.base_url == expected_config.base_url


def test_adapter_for_task_matches_original_switch_ollama_default_url(
    comprehensive_mock_config, basic_task
):
    """
    Test that Ollama falls back to default URL when none configured,
    exactly like the original switch statement did.
    """
    # Override mock to return None for ollama_base_url
    comprehensive_mock_config.shared.return_value.ollama_base_url = None

    run_config_props = KilnAgentRunConfigProperties(
        model_name="llama3.2",
        model_provider_name=ModelProviderName.ollama,
        prompt_id="simple_prompt_builder",
        structured_output_mode="json_schema",
    )

    # Get adapter from refactored function
    adapter = adapter_for_task(
        kiln_task=basic_task,
        run_config_properties=run_config_props,
    )

    # Create what original switch would have produced
    expected_config = create_config_declarative(
        ModelProviderName.ollama, run_config_props
    )

    # Both should use the default localhost URL
    assert adapter.config.base_url == "http://localhost:11434/v1"
    assert adapter.config.base_url == expected_config.base_url


@pytest.fixture
def mock_shared_config():
    with patch("kiln_ai.adapters.provider_tools.Config.shared") as mock:
        config = Mock()
        config.openai_compatible_providers = [
            {
                "name": "test_provider",
                "base_url": "https://api.test.com",
                "api_key": "test-key",
            },
            {
                "name": "no_key_provider",
                "base_url": "https://api.nokey.com",
            },
        ]
        mock.return_value = config
        yield mock


def test_lite_llm_config_no_api_key(mock_shared_config):
    """Test provider creation without API key (should work as some providers don't require it, but should pass NA to LiteLLM as it requires one)"""
    config = lite_llm_core_config_for_provider(
        ModelProviderName.openai_compatible, "no_key_provider"
    )
    assert config is not None
    assert config.additional_body_options == {"api_key": "NA"}
    assert config.base_url == "https://api.nokey.com"


@pytest.mark.parametrize(
    "provider_name",
    [
        ModelProviderName.kiln_fine_tune,
        ModelProviderName.kiln_custom_registry,
    ],
)
def test_lite_llm_core_config_for_provider_virtual_providers(
    mock_config, mock_litellm_model_entry, basic_task, provider_name
):
    # patch core_provider to return None
    with patch("kiln_ai.adapters.adapter_registry.core_provider") as mock_core_provider:
        mock_core_provider.return_value = provider_name

        # virtual providers are not supported and should raise an error
        with pytest.raises(ValueError, match="not a core provider"):
            adapter_for_task(
                basic_task,
                KilnAgentRunConfigProperties(
                    model_name="project::task::finetune",
                    model_provider_name=provider_name,
                    prompt_id="simple_prompt_builder",
                    structured_output_mode="json_schema",
                ),
            )


@pytest.mark.parametrize("enabled", [True, False])
def test_litellm_core_provider_config_copies_openai_reasoning_summaries(enabled):
    Config.shared().open_ai_reasoning_summaries = enabled

    config = litellm_core_provider_config(
        KilnAgentRunConfigProperties(
            model_name="gpt_5_4",
            model_provider_name=ModelProviderName.openai,
            prompt_id="simple_prompt_builder",
            structured_output_mode="json_schema",
        )
    )

    assert config.openai_reasoning_summaries is enabled


def test_docker_model_runner_adapter_creation(mock_config, basic_task):
    """Test Docker Model Runner adapter creation with default and custom base URL."""
    adapter = adapter_for_task(
        kiln_task=basic_task,
        run_config_properties=KilnAgentRunConfigProperties(
            model_name="llama_3_2_3b",
            model_provider_name=ModelProviderName.docker_model_runner,
            prompt_id="simple_prompt_builder",
            structured_output_mode=StructuredOutputMode.json_schema,
        ),
    )

    assert isinstance(adapter, LiteLlmAdapter)
    assert adapter.config.run_config_properties.model_name == "llama_3_2_3b"
    assert adapter.config.additional_body_options == {"api_key": "DMR"}
    assert (
        adapter.config.run_config_properties.model_provider_name
        == ModelProviderName.docker_model_runner
    )
    assert adapter.config.base_url == "http://localhost:12434/engines/llama.cpp/v1"
    assert adapter.config.default_headers is None


def test_mcp_adapter_creation(basic_task):
    run_config = McpRunConfigProperties(
        tool_reference=MCPToolReference(tool_id="mcp::local::server_id::tool_name")
    )
    adapter = adapter_for_task(
        kiln_task=basic_task,
        run_config_properties=run_config,
    )
    assert isinstance(adapter, MCPAdapter)


def test_docker_model_runner_adapter_creation_with_custom_url(mock_config, basic_task):
    """Test Docker Model Runner adapter creation with custom base URL."""
    mock_config.shared.return_value.docker_model_runner_base_url = (
        "http://custom:8080/engines/llama.cpp"
    )

    adapter = adapter_for_task(
        kiln_task=basic_task,
        run_config_properties=KilnAgentRunConfigProperties(
            model_name="llama_3_2_3b",
            model_provider_name=ModelProviderName.docker_model_runner,
            prompt_id="simple_prompt_builder",
            structured_output_mode=StructuredOutputMode.json_schema,
        ),
    )

    assert isinstance(adapter, LiteLlmAdapter)
    assert adapter.config.run_config_properties.model_name == "llama_3_2_3b"
    assert adapter.config.additional_body_options == {"api_key": "DMR"}
    assert (
        adapter.config.run_config_properties.model_provider_name
        == ModelProviderName.docker_model_runner
    )
    assert adapter.config.base_url == "http://custom:8080/engines/llama.cpp/v1"
    assert adapter.config.default_headers is None


def test_docker_model_runner_adapter_creation_with_none_url(mock_config, basic_task):
    """Test Docker Model Runner adapter creation when config URL is None."""
    mock_config.shared.return_value.docker_model_runner_base_url = None

    adapter = adapter_for_task(
        kiln_task=basic_task,
        run_config_properties=KilnAgentRunConfigProperties(
            model_name="llama_3_2_3b",
            model_provider_name=ModelProviderName.docker_model_runner,
            prompt_id="simple_prompt_builder",
            structured_output_mode=StructuredOutputMode.json_schema,
        ),
    )

    assert isinstance(adapter, LiteLlmAdapter)
    assert adapter.config.run_config_properties.model_name == "llama_3_2_3b"
    assert adapter.config.additional_body_options == {"api_key": "DMR"}
    assert (
        adapter.config.run_config_properties.model_provider_name
        == ModelProviderName.docker_model_runner
    )
    assert adapter.config.base_url == "http://localhost:12434/engines/llama.cpp/v1"
    assert adapter.config.default_headers is None


def test_user_model_builtin_provider_adapter_creation(basic_task):
    """Test adapter creation for user models with builtin providers"""
    with patch("kiln_ai.adapters.provider_tools.Config") as mock:
        config_instance = Mock()
        config_instance.user_model_registry = [
            {
                "id": "test-um-builtin",
                "provider_type": "builtin",
                "provider_id": "openai",
                "model_id": "gpt-custom",
                "overrides": {"supports_structured_output": True},
            }
        ]
        config_instance.custom_models = []
        mock.shared.return_value = config_instance

        mock_lite_llm_core_config_result = LiteLlmCoreConfig(
            additional_body_options={"api_key": "test-openai-key"},
        )

        with patch(
            "kiln_ai.adapters.adapter_registry.lite_llm_core_config_for_provider"
        ) as mock_lite_llm_core_config:
            mock_lite_llm_core_config.return_value = mock_lite_llm_core_config_result

            adapter = adapter_for_task(
                kiln_task=basic_task,
                run_config_properties=KilnAgentRunConfigProperties(
                    model_name="user_model::test-um-builtin",
                    model_provider_name=ModelProviderName.openai,
                    prompt_id="simple_prompt_builder",
                    structured_output_mode="json_schema",
                ),
            )

            assert isinstance(adapter, LiteLlmAdapter)
            mock_lite_llm_core_config.assert_called_once_with(
                ModelProviderName.openai, None
            )


def test_user_model_custom_provider_adapter_creation(basic_task):
    """Test adapter creation for user models with custom providers"""
    with patch("kiln_ai.adapters.provider_tools.Config") as mock:
        config_instance = Mock()
        config_instance.user_model_registry = [
            {
                "id": "test-um-custom",
                "provider_type": "custom",
                "provider_id": "MyProvider",
                "model_id": "custom-model",
                "overrides": {"supports_vision": True},
            }
        ]
        config_instance.custom_models = []
        config_instance.openai_compatible_providers = [
            {
                "name": "MyProvider",
                "base_url": "https://my-provider.com/v1",
                "api_key": "my-key",
            },
        ]
        mock.shared.return_value = config_instance

        mock_lite_llm_core_config_result = LiteLlmCoreConfig(
            base_url="https://my-provider.com/v1",
            additional_body_options={"api_key": "my-key"},
        )

        with patch(
            "kiln_ai.adapters.adapter_registry.lite_llm_core_config_for_provider"
        ) as mock_lite_llm_core_config:
            mock_lite_llm_core_config.return_value = mock_lite_llm_core_config_result

            adapter = adapter_for_task(
                kiln_task=basic_task,
                run_config_properties=KilnAgentRunConfigProperties(
                    model_name="user_model::test-um-custom",
                    model_provider_name=ModelProviderName.openai_compatible,
                    prompt_id="simple_prompt_builder",
                    structured_output_mode="json_schema",
                ),
            )

            assert isinstance(adapter, LiteLlmAdapter)
            # Should call with custom provider name
            mock_lite_llm_core_config.assert_called_once_with(
                ModelProviderName.openai_compatible, "MyProvider"
            )
            assert adapter.config.base_url == "https://my-provider.com/v1"


def test_adapter_for_task_rejects_kiln_agent_non_instance(basic_task):
    class FakeRunConfig:
        type = "kiln_agent"

    with pytest.raises(
        ValueError,
        match="KilnAgentRunConfigProperties is required for kiln_agent adapters",
    ):
        adapter_for_task(
            kiln_task=basic_task,
            run_config_properties=FakeRunConfig(),  # type: ignore[arg-type]
        )


class TestLoadSkillsForTask:
    def test_returns_empty_for_mcp_run_config(self, basic_task):
        run_config = McpRunConfigProperties(
            tool_reference=MCPToolReference(tool_id="mcp::local::s::t"),
        )
        assert load_skills_for_task(basic_task, run_config) == {}

    @pytest.fixture
    def _agent_config(self):
        def _make(**overrides) -> KilnAgentRunConfigProperties:
            defaults = dict(
                model_name="gpt-4o",
                model_provider_name="openai",
                prompt_id="simple_prompt_builder",
                structured_output_mode="json_schema",
            )
            defaults.update(overrides)
            return KilnAgentRunConfigProperties(**defaults)

        return _make

    def test_returns_empty_when_no_tools_config(self, basic_task, _agent_config):
        assert load_skills_for_task(basic_task, _agent_config()) == {}

    def test_returns_empty_when_no_skill_tool_ids(self, basic_task, _agent_config):
        rc = _agent_config(
            tools_config=ToolsRunConfig(tools=["kiln_tool::add_numbers"])
        )
        assert load_skills_for_task(basic_task, rc) == {}

    def test_returns_empty_when_no_parent_project(self, _agent_config):
        task = datamodel.Task(name="orphan", instruction="do something")
        rc = _agent_config(
            tools_config=ToolsRunConfig(tools=["kiln_tool::skill::skill_123"])
        )
        assert load_skills_for_task(task, rc) == {}

    def test_bulk_loads_skills(self, tmp_path, _agent_config):
        project = datamodel.Project(name="test_project", path=tmp_path / "project.kiln")
        project.save_to_file()
        task = datamodel.Task(
            name="test_task", instruction="do something", parent=project
        )
        task.save_to_file()
        skill_a = Skill(name="skill-a", description="Skill A", parent=project)
        skill_a.save_to_file()
        skill_a.save_skill_md("body a")
        skill_b = Skill(name="skill-b", description="Skill B", parent=project)
        skill_b.save_to_file()
        skill_b.save_skill_md("body b")

        rc = _agent_config(
            tools_config=ToolsRunConfig(
                tools=[
                    f"kiln_tool::skill::{skill_a.id}",
                    f"kiln_tool::skill::{skill_b.id}",
                    "kiln_tool::add_numbers",
                ]
            ),
        )
        result = load_skills_for_task(task, rc)

        assert set(result.keys()) == {skill_a.id, skill_b.id}
        assert result[skill_a.id].name == "skill-a"
        assert result[skill_b.id].name == "skill-b"


class TestValidateRunConfigToolNames:
    @pytest.fixture
    def _agent_config(self):
        def _make(**overrides) -> KilnAgentRunConfigProperties:
            defaults = dict(
                model_name="gpt-4o",
                model_provider_name="openai",
                prompt_id="simple_prompt_builder",
                structured_output_mode="json_schema",
            )
            defaults.update(overrides)
            return KilnAgentRunConfigProperties(**defaults)

        return _make

    @pytest.fixture
    def project_task(self, tmp_path):
        project = datamodel.Project(name="test_project", path=tmp_path / "project.kiln")
        project.save_to_file()
        task = datamodel.Task(
            name="test_task", instruction="do something", parent=project
        )
        task.save_to_file()
        return project, task

    def _make_code_tool(self, project, function_name: str) -> CodeTool:
        code_tool = CodeTool(
            name=function_name,
            tool_function_name=function_name,
            tool_description="d",
            parameters_schema={"type": "object", "properties": {}},
            code="def run() -> str:\n    return 'ok'\n",
            parent=project,
        )
        code_tool.save_to_file()
        return code_tool

    async def test_noop_for_mcp_run_config(self, basic_task):
        run_config = McpRunConfigProperties(
            tool_reference=MCPToolReference(tool_id="mcp::local::s::t"),
        )
        await validate_run_config_tool_names(basic_task, run_config)

    async def test_noop_without_tools(self, basic_task, _agent_config):
        await validate_run_config_tool_names(basic_task, _agent_config())
        await validate_run_config_tool_names(
            basic_task, _agent_config(tools_config=ToolsRunConfig(tools=[]))
        )

    async def test_accepts_unique_names(self, project_task, _agent_config):
        project, task = project_task
        tool_a = self._make_code_tool(project, "tool_a")
        tool_b = self._make_code_tool(project, "tool_b")
        skill = Skill(name="my-skill", description="d", parent=project)
        skill.save_to_file()
        skill.save_skill_md("body")

        rc = _agent_config(
            tools_config=ToolsRunConfig(
                tools=[
                    f"kiln_tool::code::{tool_a.id}",
                    f"kiln_tool::code::{tool_b.id}",
                    f"kiln_tool::skill::{skill.id}",
                ]
            )
        )
        await validate_run_config_tool_names(task, rc)

    async def test_rejects_duplicate_function_names(self, project_task, _agent_config):
        project, task = project_task
        dup_a = self._make_code_tool(project, "dup_tool")
        dup_b = self._make_code_tool(project, "dup_tool")

        rc = _agent_config(
            tools_config=ToolsRunConfig(
                tools=[
                    f"kiln_tool::code::{dup_a.id}",
                    f"kiln_tool::code::{dup_b.id}",
                ]
            )
        )
        with pytest.raises(ValueError, match="share the same function name: dup_tool"):
            await validate_run_config_tool_names(task, rc)

    async def test_rejects_duplicate_skill_names(self, project_task, _agent_config):
        project, task = project_task
        skill_ids = []
        for _ in range(2):
            skill = Skill(name="dup-skill", description="d", parent=project)
            skill.save_to_file()
            skill.save_skill_md("body")
            skill_ids.append(skill.id)

        rc = _agent_config(
            tools_config=ToolsRunConfig(
                tools=[f"kiln_tool::skill::{sid}" for sid in skill_ids]
            )
        )
        with pytest.raises(ValueError, match="Duplicate skill name 'dup-skill'"):
            await validate_run_config_tool_names(task, rc)

    async def test_rejects_unresolvable_tool_id(self, project_task, _agent_config):
        _, task = project_task
        rc = _agent_config(
            tools_config=ToolsRunConfig(tools=["kiln_tool::code::missing_id"])
        )
        with pytest.raises(ValueError, match="Code tool not found"):
            await validate_run_config_tool_names(task, rc)

    async def test_rejects_missing_skill_id(self, project_task, _agent_config):
        _, task = project_task
        rc = _agent_config(
            tools_config=ToolsRunConfig(tools=["kiln_tool::skill::missing_id"])
        )
        with pytest.raises(ValueError, match="not found in the project: missing_id"):
            await validate_run_config_tool_names(task, rc)

    def _make_openenv_server(self, project, name: str = "depot") -> OpenEnvServer:
        openenv_server = OpenEnvServer(name=name, parent=project)
        openenv_server.save_to_file()
        return openenv_server

    async def test_accepts_openenv_tools_of_an_existing_openenv_server(
        self, project_task, _agent_config
    ):
        """OpenEnv tools resolve only inside an episode, so creation checks the environment
        exists without resolving them."""
        project, task = project_task
        openenv_server = self._make_openenv_server(project)
        code_tool = self._make_code_tool(project, "lookup")
        rc = _agent_config(
            tools_config=ToolsRunConfig(
                tools=[
                    build_openenv_tool_id(openenv_server.id, "graphql"),
                    build_openenv_tool_id(openenv_server.id, "search"),
                    f"kiln_tool::code::{code_tool.id}",
                ]
            )
        )
        await validate_run_config_tool_names(task, rc)

    async def test_openenv_tool_still_refused_outside_an_episode(
        self, project_task, _agent_config
    ):
        """Validation accepts an environment tool, and tool_from_id still refuses it
        outside an episode."""
        project, task = project_task
        openenv_server = self._make_openenv_server(project)
        tool_id = build_openenv_tool_id(openenv_server.id, "graphql")
        await validate_run_config_tool_names(
            task, _agent_config(tools_config=ToolsRunConfig(tools=[tool_id]))
        )
        with pytest.raises(ValueError, match="can only be used while an episode"):
            tool_from_id(tool_id, task)

    async def test_rejects_openenv_tool_of_unknown_openenv_server(
        self, project_task, _agent_config
    ):
        _, task = project_task
        rc = _agent_config(
            tools_config=ToolsRunConfig(
                tools=[build_openenv_tool_id("no_such_openenv", "graphql")]
            )
        )
        with pytest.raises(
            ValueError, match=r"OpenEnv server\(s\) no_such_openenv .* not found"
        ):
            await validate_run_config_tool_names(task, rc)

    async def test_rejects_openenv_tools_for_task_without_project(
        self, basic_task, _agent_config
    ):
        rc = _agent_config(
            tools_config=ToolsRunConfig(
                tools=[build_openenv_tool_id("openenv1", "graphql")]
            )
        )
        with pytest.raises(ValueError, match="require the task to belong to a project"):
            await validate_run_config_tool_names(basic_task, rc)

    async def test_rejects_openenv_tools_from_two_openenv_servers(
        self, project_task, _agent_config
    ):
        project, task = project_task
        openenv_server_a = self._make_openenv_server(project, "a")
        openenv_server_b = self._make_openenv_server(project, "b")
        rc = _agent_config(
            tools_config=ToolsRunConfig(
                tools=[
                    build_openenv_tool_id(openenv_server_a.id, "graphql"),
                    build_openenv_tool_id(openenv_server_b.id, "search"),
                ]
            )
        )
        with pytest.raises(ValueError, match=r"more than one OpenEnv server \(a, b\)"):
            await validate_run_config_tool_names(task, rc)

    def _make_code_tool_reaching(
        self, project, function_name: str, openenv_tool_id: str
    ):
        code_tool = CodeTool(
            name=function_name,
            tool_function_name=function_name,
            tool_description="d",
            parameters_schema={"type": "object", "properties": {}},
            code="def run() -> str:\n    return 'ok'\n",
            tool_allowlist=[openenv_tool_id],
            parent=project,
        )
        code_tool.save_to_file()
        return code_tool

    async def test_rejects_second_openenv_server_reached_through_code_tool(
        self, project_task, _agent_config
    ):
        project, task = project_task
        openenv_server_a = self._make_openenv_server(project, "a")
        openenv_server_b = self._make_openenv_server(project, "b")
        code_tool = self._make_code_tool_reaching(
            project, "lookup", build_openenv_tool_id(openenv_server_b.id, "search")
        )
        rc = _agent_config(
            tools_config=ToolsRunConfig(
                tools=[
                    build_openenv_tool_id(openenv_server_a.id, "graphql"),
                    f"kiln_tool::code::{code_tool.id}",
                ]
            )
        )
        with pytest.raises(ValueError, match=r"b \(code tool lookup\)"):
            await validate_run_config_tool_names(task, rc)

    async def test_accepts_one_openenv_server_reached_only_through_code_tool(
        self, project_task, _agent_config
    ):
        project, task = project_task
        openenv_server = self._make_openenv_server(project)
        code_tool = self._make_code_tool_reaching(
            project, "lookup", build_openenv_tool_id(openenv_server.id, "search")
        )
        rc = _agent_config(
            tools_config=ToolsRunConfig(tools=[f"kiln_tool::code::{code_tool.id}"])
        )
        await validate_run_config_tool_names(task, rc)

    def test_released_validate_openenv_tool_ids_checks_only_listed_ids(
        self, project_task
    ):
        """The released signature and behaviour: the OpenEnv tool ids alone, passed by
        keyword, and a code tool reaching another OpenEnv server isn't followed."""
        project, task = project_task
        openenv_server_a = self._make_openenv_server(project, "a")
        openenv_server_b = self._make_openenv_server(project, "b")
        self._make_code_tool_reaching(
            project, "lookup", build_openenv_tool_id(openenv_server_b.id, "search")
        )
        validate_openenv_tool_ids(
            task=task,
            openenv_tool_ids=[build_openenv_tool_id(openenv_server_a.id, "graphql")],
            project_tool_names=["lookup"],
        )
        with pytest.raises(ValueError, match="lists tools from more than one OpenEnv"):
            validate_openenv_tool_ids(
                task,
                [
                    build_openenv_tool_id(openenv_server_a.id, "graphql"),
                    build_openenv_tool_id(openenv_server_b.id, "search"),
                ],
                [],
            )
        with pytest.raises(ValueError, match="share the same function name: graphql"):
            validate_openenv_tool_ids(
                task,
                [build_openenv_tool_id(openenv_server_a.id, "graphql")],
                ["graphql"],
            )

    def test_tools_without_openenv_need_no_project(self, basic_task):
        validate_run_config_openenv_tools(basic_task, ["kiln_tool::add_numbers"], [])

    def test_openenv_tools_need_a_project(self, basic_task):
        with pytest.raises(ValueError, match="require the task to belong to a project"):
            validate_run_config_openenv_tools(
                basic_task, ["kiln_tool::openenv::acme::search"], []
            )

    def test_released_validate_openenv_tool_ids_needs_a_project(self, basic_task):
        with pytest.raises(ValueError, match="require the task to belong to a project"):
            validate_openenv_tool_ids(basic_task, [], [])

    async def test_rejects_openenv_tool_colliding_with_project_tool(
        self, project_task, _agent_config
    ):
        project, task = project_task
        openenv_server = self._make_openenv_server(project)
        code_tool = self._make_code_tool(project, "graphql")
        rc = _agent_config(
            tools_config=ToolsRunConfig(
                tools=[
                    build_openenv_tool_id(openenv_server.id, "graphql"),
                    f"kiln_tool::code::{code_tool.id}",
                ]
            )
        )
        with pytest.raises(ValueError, match="share the same function name: graphql"):
            await validate_run_config_tool_names(task, rc)

    async def test_rejects_openenv_tool_named_like_skill_loader(
        self, project_task, _agent_config
    ):
        project, task = project_task
        openenv_server = self._make_openenv_server(project)
        skill = Skill(name="my-skill", description="d", parent=project)
        skill.save_to_file()
        skill.save_skill_md("body")
        rc = _agent_config(
            tools_config=ToolsRunConfig(
                tools=[
                    build_openenv_tool_id(openenv_server.id, "skill"),
                    f"kiln_tool::skill::{skill.id}",
                ]
            )
        )
        with pytest.raises(ValueError, match="share the same function name: skill"):
            await validate_run_config_tool_names(task, rc)

    async def test_openenv_tools_do_not_skip_project_tool_checks(
        self, project_task, _agent_config
    ):
        """A missing skill or tool is still refused when environment tools are listed too."""
        project, task = project_task
        openenv_server = self._make_openenv_server(project)
        openenv_tool = build_openenv_tool_id(openenv_server.id, "graphql")
        rc = _agent_config(
            tools_config=ToolsRunConfig(
                tools=[openenv_tool, "kiln_tool::skill::missing_id"]
            )
        )
        with pytest.raises(ValueError, match="not found in the project: missing_id"):
            await validate_run_config_tool_names(task, rc)
        rc = _agent_config(
            tools_config=ToolsRunConfig(
                tools=[openenv_tool, "kiln_tool::code::missing"]
            )
        )
        with pytest.raises(ValueError, match="Code tool not found"):
            await validate_run_config_tool_names(task, rc)


class TestAdapterRouting:
    """adapter_for_task dispatches on the model entry's `adapter` field."""

    def test_jev_entry_routes_to_jev_adapter(self, mock_config, basic_task):
        with patch(
            "kiln_ai.adapters.adapter_registry.kiln_model_provider_from"
        ) as mock_lookup:
            mock_lookup.return_value = KilnModelProvider(
                name=ModelProviderName.typesafe,
                model_id="jev-test",
                adapter=ModelAdapterId.jev,
            )
            adapter = adapter_for_task(
                kiln_task=basic_task,
                run_config_properties=KilnAgentRunConfigProperties(
                    model_name="jev_1_13",
                    model_provider_name=ModelProviderName.typesafe,
                    prompt_id="simple_prompt_builder",
                    structured_output_mode="json_schema",
                ),
            )

        assert isinstance(adapter, JevAdapter)
        assert adapter.adapter_name() == "kiln_jev_adapter"

    @pytest.mark.parametrize(
        "model_name", ["gpt_6_luna_decisions", "jev_1_13", "clef_flash"]
    )
    def test_built_in_openrouter_decision_model_routes_to_jev_adapter(
        self, mock_config, basic_task, model_name
    ):
        """No lookups mocked: the real model list sends an OpenRouter decision model to
        the Jev adapter, which talks to OpenRouter."""
        adapter = adapter_for_task(
            kiln_task=basic_task,
            run_config_properties=KilnAgentRunConfigProperties(
                model_name=model_name,
                model_provider_name=ModelProviderName.openrouter,
                prompt_id="simple_prompt_builder",
                structured_output_mode="json_schema",
            ),
        )

        assert isinstance(adapter, JevAdapter)
        assert adapter.model_provider().name == ModelProviderName.openrouter

    def test_built_in_openrouter_chat_model_still_routes_to_litellm(
        self, mock_config, basic_task
    ):
        adapter = adapter_for_task(
            kiln_task=basic_task,
            run_config_properties=KilnAgentRunConfigProperties(
                model_name="gpt_6_luna",
                model_provider_name=ModelProviderName.openrouter,
                prompt_id="simple_prompt_builder",
                structured_output_mode="json_schema",
            ),
        )

        assert isinstance(adapter, LiteLlmAdapter)

    def test_default_entry_routes_to_litellm_adapter(
        self, mock_config, mock_lite_llm_core_config_for_provider, basic_task
    ):
        mock_lite_llm_core_config_for_provider.return_value = LiteLlmCoreConfig(
            additional_body_options={"api_key": "test-openai-key"},
        )
        with patch(
            "kiln_ai.adapters.adapter_registry.kiln_model_provider_from"
        ) as mock_lookup:
            mock_lookup.return_value = KilnModelProvider(
                name=ModelProviderName.openai, model_id="gpt-4o"
            )
            adapter = adapter_for_task(
                kiln_task=basic_task,
                run_config_properties=KilnAgentRunConfigProperties(
                    model_name="gpt_4o",
                    model_provider_name=ModelProviderName.openai,
                    prompt_id="simple_prompt_builder",
                    structured_output_mode="json_schema",
                ),
            )

        assert isinstance(adapter, LiteLlmAdapter)

    def test_custom_registry_model_routes_through_the_real_resolver(
        self, mock_config, basic_task
    ):
        """No lookups mocked: the legacy `provider::model_id` slug resolves to a real
        model entry, which routes to LiteLLM under the underlying provider."""
        adapter = adapter_for_task(
            kiln_task=basic_task,
            run_config_properties=KilnAgentRunConfigProperties(
                model_name="openai::gpt-4-turbo",
                model_provider_name=ModelProviderName.kiln_custom_registry,
                prompt_id="simple_prompt_builder",
                structured_output_mode="json_schema",
            ),
        )

        assert isinstance(adapter, LiteLlmAdapter)
        assert adapter.config.additional_body_options["api_key"] == "test-openai-key"

    def test_user_registry_model_under_typesafe_routes_to_jev_adapter(
        self, mock_config, basic_task
    ):
        entry = UserModelEntry(
            provider_type="builtin",
            provider_id=ModelProviderName.typesafe,
            model_id="jev-preview",
        )
        with patch(
            "kiln_ai.adapters.provider_tools.get_all_user_models", return_value=[entry]
        ):
            adapter = adapter_for_task(
                kiln_task=basic_task,
                run_config_properties=KilnAgentRunConfigProperties(
                    model_name=f"user_model::{entry.id}",
                    model_provider_name=ModelProviderName.typesafe,
                    prompt_id="simple_prompt_builder",
                    structured_output_mode="json_schema",
                ),
            )

        assert isinstance(adapter, JevAdapter)
