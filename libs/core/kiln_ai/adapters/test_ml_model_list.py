from collections import Counter

import pytest

from kiln_ai.adapters.ml_model_list import (
    MODEL_TYPE_DECISION,
    MODEL_TYPE_LLM,
    KilnModel,
    KilnModelProvider,
    ModelAdapterId,
    ModelName,
    built_in_models,
    built_in_models_from_provider,
    default_structured_output_mode_for_model_provider,
    default_thinking_level_for_model_provider,
    get_model_by_name,
)
from kiln_ai.adapters.model_agent_info import (
    BANNED_NOTE_WORDS,
    MODEL_NOTE_LABELS,
    MODEL_TAGS,
    PROVIDER_ENTRY_TAGS,
    TagKind,
)
from kiln_ai.adapters.pytest_prerelease_whitelist import PRERELEASE_CHAT_MODELS
from kiln_ai.adapters.test_model_agent_info import (
    assert_note_format,
    assert_valid_note,
    assert_valid_tags,
)
from kiln_ai.adapters.user_model_entry import UserModelEntry
from kiln_ai.datamodel.datamodel_enums import ModelProviderName, StructuredOutputMode


class TestDefaultStructuredOutputModeForModelProvider:
    """Test cases for default_structured_output_mode_for_model_provider function"""

    def test_valid_model_and_provider_returns_provider_mode(self):
        """Test that valid model and provider returns the provider's structured output mode"""
        # GPT 4.1 has OpenAI provider with json_schema mode
        result = default_structured_output_mode_for_model_provider(
            model_name="gpt_4_1",
            provider=ModelProviderName.openai,
        )
        assert result == StructuredOutputMode.json_schema

    def test_valid_model_different_provider_modes(self):
        """Test that different providers for the same model return different modes"""
        # Claude 3.5 Sonnet has different modes for different providers
        # Anthropic provider uses function_calling
        result_anthropic = default_structured_output_mode_for_model_provider(
            model_name="claude_3_5_sonnet",
            provider=ModelProviderName.anthropic,
        )
        assert result_anthropic == StructuredOutputMode.function_calling

        # Vertex provider uses function_calling_weak
        result_vertex = default_structured_output_mode_for_model_provider(
            model_name="claude_3_5_sonnet",
            provider=ModelProviderName.vertex,
        )
        assert result_vertex == StructuredOutputMode.function_calling_weak

    def test_invalid_model_name_returns_default(self):
        """Test that invalid model name returns the default value"""
        result = default_structured_output_mode_for_model_provider(
            model_name="invalid_model_name",
            provider=ModelProviderName.openai,
        )
        assert result == StructuredOutputMode.default

    def test_invalid_model_name_returns_custom_default(self):
        """Test that invalid model name returns custom default when specified"""
        custom_default = StructuredOutputMode.json_instructions
        result = default_structured_output_mode_for_model_provider(
            model_name="invalid_model_name",
            provider=ModelProviderName.openai,
            default=custom_default,
        )
        assert result == custom_default

    def test_valid_model_invalid_provider_returns_default(self):
        """Test that valid model but invalid provider returns default"""
        result = default_structured_output_mode_for_model_provider(
            model_name="gpt_4_1",
            provider=ModelProviderName.gemini_api,  # GPT 4.1 doesn't have gemini_api provider
        )
        assert result == StructuredOutputMode.default

    def test_disallowed_modes_returns_default(self):
        """Test that when provider's mode is in disallowed_modes, returns default"""
        # GPT 4.1 OpenAI provider uses json_schema, but we disallow it
        result = default_structured_output_mode_for_model_provider(
            model_name="gpt_4_1",
            provider=ModelProviderName.openai,
            disallowed_modes=[StructuredOutputMode.json_schema],
        )
        assert result == StructuredOutputMode.default

    def test_disallowed_modes_with_custom_default(self):
        """Test disallowed modes with custom default value"""
        custom_default = StructuredOutputMode.json_instructions
        result = default_structured_output_mode_for_model_provider(
            model_name="gpt_4_1",
            provider=ModelProviderName.openai,
            default=custom_default,
            disallowed_modes=[StructuredOutputMode.json_schema],
        )
        assert result == custom_default

    def test_empty_disallowed_modes_list(self):
        """Test that empty disallowed_modes list works correctly"""
        result = default_structured_output_mode_for_model_provider(
            model_name="gpt_4_1",
            provider=ModelProviderName.openai,
            disallowed_modes=[],
        )
        assert result == StructuredOutputMode.json_schema

    def test_multiple_disallowed_modes(self):
        """Test with multiple disallowed modes"""
        result = default_structured_output_mode_for_model_provider(
            model_name="gpt_4_1",
            provider=ModelProviderName.openai,
            disallowed_modes=[
                StructuredOutputMode.json_schema,
                StructuredOutputMode.function_calling,
            ],
        )
        assert result == StructuredOutputMode.default

    def test_reasoning_model_with_different_providers(self):
        """Test reasoning models that have different structured output modes"""
        # DeepSeek R1 uses json_instructions for reasoning
        result = default_structured_output_mode_for_model_provider(
            model_name="deepseek_r1",
            provider=ModelProviderName.openrouter,
        )
        assert result == StructuredOutputMode.json_instructions

    @pytest.mark.parametrize(
        "model_name,provider,expected_mode",
        [
            ("gpt_4o", ModelProviderName.openai, StructuredOutputMode.json_schema),
            (
                "claude_3_5_haiku",
                ModelProviderName.anthropic,
                StructuredOutputMode.function_calling,
            ),
            (
                "gemini_2_5_pro",
                ModelProviderName.gemini_api,
                StructuredOutputMode.json_schema,
            ),
            ("llama_3_1_8b", ModelProviderName.groq, StructuredOutputMode.default),
            (
                "qwq_32b",
                ModelProviderName.together_ai,
                StructuredOutputMode.json_instructions,
            ),
        ],
    )
    def test_parametrized_valid_combinations(self, model_name, provider, expected_mode):
        """Test multiple valid model/provider combinations"""
        result = default_structured_output_mode_for_model_provider(
            model_name=model_name,
            provider=provider,
        )
        assert result == expected_mode

    def test_model_with_single_provider(self):
        """Test model that only has one provider"""
        # Find a model with only one provider for this test
        model = get_model_by_name(ModelName.gpt_4_1_nano)
        assert len(model.providers) >= 1  # Verify it has providers

        first_provider = model.providers[0]
        result = default_structured_output_mode_for_model_provider(
            model_name="gpt_4_1_nano",
            provider=first_provider.name,
        )
        assert result == first_provider.structured_output_mode


class TestDefaultThinkingLevelForModelProvider:
    def test_uses_default_thinking_level(self):
        result = default_thinking_level_for_model_provider(
            model_name=ModelName.gpt_5.value,
            provider=ModelProviderName.openai,
        )
        assert result == "medium"

    def test_missing_default_returns_none(self):
        result = default_thinking_level_for_model_provider(
            model_name=ModelName.gpt_4o.value,
            provider=ModelProviderName.openai,
        )
        assert result is None

    def test_unknown_model_returns_none(self):
        result = default_thinking_level_for_model_provider(
            model_name="unknown-model",
            provider=ModelProviderName.openrouter,
        )
        assert result is None


class TestThinkingLevelMetadata:
    def test_default_thinking_level_validator(self):
        with pytest.raises(
            ValueError,
            match="default_thinking_level must be one of the available_thinking_levels values",
        ):
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="test-model",
                available_thinking_levels={"Low": "low"},
                default_thinking_level="high",
            )

    def test_openrouter_reasoning_object_requires_openrouter(self):
        with pytest.raises(
            ValueError,
            match="openrouter_reasoning_object can only be true when provider is openrouter",
        ):
            KilnModelProvider(
                name=ModelProviderName.openai,
                model_id="gpt-4.1",
                openrouter_reasoning_object=True,
            )


class TestBuiltInModelsFromProvider:
    """Test cases for built_in_models_from_provider function"""

    def test_valid_model_and_provider_returns_provider(self):
        """Test that valid model and provider returns the correct provider configuration"""
        # GPT 4.1 has OpenAI provider
        result = built_in_models_from_provider(
            provider_name=ModelProviderName.openai,
            model_name="gpt_4_1",
        )
        assert result is not None
        assert result.name == ModelProviderName.openai
        assert result.model_id == "gpt-4.1"
        assert result.supports_logprobs is True
        assert result.suggested_for_data_gen is False

    def test_valid_model_different_provider_returns_correct_provider(self):
        """Test that different providers for the same model return different configurations"""
        # GPT 4.1 has multiple providers with different configurations
        openai_provider = built_in_models_from_provider(
            provider_name=ModelProviderName.openai,
            model_name="gpt_4_1",
        )
        openrouter_provider = built_in_models_from_provider(
            provider_name=ModelProviderName.openrouter,
            model_name="gpt_4_1",
        )

        assert openai_provider is not None
        assert openrouter_provider is not None
        assert openai_provider.name == ModelProviderName.openai
        assert openrouter_provider.name == ModelProviderName.openrouter
        assert openai_provider.model_id == "gpt-4.1"
        assert openrouter_provider.model_id == "openai/gpt-4.1"

    def test_invalid_model_name_returns_none(self):
        """Test that invalid model name returns None"""
        result = built_in_models_from_provider(
            provider_name=ModelProviderName.openai,
            model_name="invalid_model_name",
        )
        assert result is None

    def test_valid_model_invalid_provider_returns_none(self):
        """Test that valid model but invalid provider returns None"""
        result = built_in_models_from_provider(
            provider_name=ModelProviderName.gemini_api,  # GPT 4.1 doesn't have gemini_api provider
            model_name="gpt_4_1",
        )
        assert result is None

    def test_model_with_single_provider(self):
        """Test model that only has one provider"""
        # Find a model with only one provider for this test
        model = get_model_by_name(ModelName.gpt_4_1_nano)
        assert len(model.providers) >= 1  # Verify it has providers

        first_provider = model.providers[0]
        result = built_in_models_from_provider(
            provider_name=first_provider.name,
            model_name="gpt_4_1_nano",
        )
        assert result is not None
        assert result.name == first_provider.name
        assert result.model_id == first_provider.model_id

    def test_model_with_multiple_providers(self):
        """Test model that has multiple providers"""
        # GPT 4.1 has multiple providers
        openai_result = built_in_models_from_provider(
            provider_name=ModelProviderName.openai,
            model_name="gpt_4_1",
        )
        openrouter_result = built_in_models_from_provider(
            provider_name=ModelProviderName.openrouter,
            model_name="gpt_4_1",
        )
        azure_result = built_in_models_from_provider(
            provider_name=ModelProviderName.azure_openai,
            model_name="gpt_4_1",
        )

        assert openai_result is not None
        assert openrouter_result is not None
        assert azure_result is not None
        assert openai_result.name == ModelProviderName.openai
        assert openrouter_result.name == ModelProviderName.openrouter
        assert azure_result.name == ModelProviderName.azure_openai

    def test_case_sensitive_model_name(self):
        """Test that model name matching is case sensitive"""
        # Should return None for case-mismatched model name
        result = built_in_models_from_provider(
            provider_name=ModelProviderName.openai,
            model_name="GPT_4_1",  # Wrong case
        )
        assert result is None

    def test_provider_specific_attributes(self):
        """Test that provider-specific attributes are correctly returned"""
        # Test a provider with specific attributes like multimodal_capable
        result = built_in_models_from_provider(
            provider_name=ModelProviderName.openai,
            model_name="gpt_4_1",
        )
        assert result is not None
        assert result.multimodal_capable is True
        assert result.supports_doc_extraction is True
        assert result.multimodal_mime_types is not None
        assert len(result.multimodal_mime_types) > 0

    def test_provider_without_special_attributes(self):
        """Test provider that doesn't have special attributes"""
        # Test a simpler provider configuration
        result = built_in_models_from_provider(
            provider_name=ModelProviderName.openrouter,
            model_name="mistral_nemo",
        )
        assert result is not None
        assert result.multimodal_capable is False  # Should be False for nano
        assert result.supports_doc_extraction is False

    @pytest.mark.parametrize(
        "model_name,provider,expected_model_id",
        [
            ("gpt_4o", ModelProviderName.openai, "gpt-4o"),
            (
                "claude_3_5_haiku",
                ModelProviderName.anthropic,
                "claude-3-5-haiku-20241022",
            ),
            ("gemini_2_5_pro", ModelProviderName.gemini_api, "gemini-2.5-pro"),
            ("llama_3_1_8b", ModelProviderName.groq, "llama-3.1-8b-instant"),
        ],
    )
    def test_parametrized_valid_combinations(
        self, model_name, provider, expected_model_id
    ):
        """Test multiple valid model/provider combinations"""
        result = built_in_models_from_provider(
            provider_name=provider,
            model_name=model_name,
        )
        assert result is not None
        assert result.name == provider
        assert result.model_id == expected_model_id

    def test_empty_string_model_name(self):
        """Test that empty string model name returns None"""
        result = built_in_models_from_provider(
            provider_name=ModelProviderName.openai,
            model_name="",
        )
        assert result is None

    def test_none_model_name(self):
        """Test that None model name returns None"""
        result = built_in_models_from_provider(
            provider_name=ModelProviderName.openai,
            model_name=None,  # type: ignore
        )
        assert result is None

    def test_all_built_in_models_have_valid_providers(self):
        """Test that all built-in models have at least one valid provider"""
        for model in built_in_models:
            assert len(model.providers) > 0, f"Model {model.name} has no providers"
            for provider in model.providers:
                # Test that we can retrieve each provider
                result = built_in_models_from_provider(
                    provider_name=provider.name,
                    model_name=model.name,
                )
                assert result is not None, (
                    f"Could not retrieve provider {provider.name} for model {model.name}"
                )
                assert result.name == provider.name
                assert result.model_id == provider.model_id


def test_uncensored():
    """Test that uncensored is set correctly"""
    model = get_model_by_name(ModelName.grok_3_mini)
    for provider in model.providers:
        assert provider.uncensored
        assert not provider.suggested_for_uncensored_data_gen

    model = get_model_by_name(ModelName.gpt_4_1_nano)
    for provider in model.providers:
        assert not provider.uncensored
        assert not provider.suggested_for_uncensored_data_gen

    model = get_model_by_name(ModelName.dolphin_2_9_8x22b)
    for provider in model.providers:
        if not provider.deprecated:
            assert provider.uncensored
            assert provider.suggested_for_uncensored_data_gen


def test_deprecated_providers_not_suggested():
    """Deprecated providers should not be suggested for anything"""
    for model in built_in_models:
        for provider in model.providers:
            if provider.deprecated:
                assert not provider.suggested_for_evals, (
                    f"{model.name} / {provider.name} ({provider.model_id}) is deprecated but suggested_for_evals=True"
                )
                assert not provider.suggested_for_data_gen, (
                    f"{model.name} / {provider.name} ({provider.model_id}) is deprecated but suggested_for_data_gen=True"
                )
                assert not provider.suggested_for_uncensored_data_gen, (
                    f"{model.name} / {provider.name} ({provider.model_id}) is deprecated but suggested_for_uncensored_data_gen=True"
                )
                assert not provider.suggested_for_synthetic_user, (
                    f"{model.name} / {provider.name} ({provider.model_id}) is deprecated but suggested_for_synthetic_user=True"
                )


def test_suggested_for_synthetic_user():
    """The synthetic user only writes plain-text chat turns, so this set is
    deliberately mid-tier: fast and cheap models rather than the frontier ones
    the eval and data-gen flags carry. Pinned by name so a curation pass has to
    say so."""
    expected = {
        ModelName.gpt_5_6_terra,
        ModelName.gpt_5_6_luna,
        ModelName.claude_sonnet_5_5,
        ModelName.deepseek_4_flash,
        ModelName.gemini_3_8_flash,
        ModelName.glm_5_3_flash,
        ModelName.claude_haiku_5_5,
    }

    suggested = {
        ModelName(model.name)
        for model in built_in_models
        for provider in model.providers
        if provider.suggested_for_synthetic_user
    }
    assert suggested == expected

    # Every live provider of a suggested model carries the flag, so the
    # suggestion does not depend on which provider the user happens to have
    # connected. Deprecated providers are excluded: nothing is suggested on
    # those.
    for model_name in expected:
        model = get_model_by_name(model_name)
        for provider in model.providers:
            if provider.deprecated:
                continue
            assert provider.suggested_for_synthetic_user, (
                f"{model.name} / {provider.name} is missing suggested_for_synthetic_user"
            )


def test_openai_reasoning_summary_only_on_responses_capable_openai_providers():
    """Exactly these OpenAI-direct providers request the "auto" summary mode, and no
    other provider sets openai_reasoning_summary. Setting it anywhere else changes this
    contract, not just the list."""
    expected = {
        ModelName.gpt_6_3_astra,
        ModelName.gpt_6_2_astra,
        ModelName.gpt_6_2_sol,
        ModelName.gpt_6_1_sol,
        ModelName.gpt_6_1_terra,
        ModelName.gpt_6_astra,
        ModelName.gpt_6_sol,
        ModelName.gpt_6_luna,
        ModelName.gpt_5_6_sol,
        ModelName.gpt_5_6_terra,
        ModelName.gpt_5_6_luna,
        ModelName.gpt_5_5,
        ModelName.gpt_5_4,
        ModelName.gpt_5_4_pro,
        ModelName.gpt_5_2_pro,
    }

    with_summary = {
        (model.name, provider.name): provider.openai_reasoning_summary
        for model in built_in_models
        for provider in model.providers
        if provider.openai_reasoning_summary is not None
    }

    assert with_summary == {
        (model_name.value, ModelProviderName.openai): "auto" for model_name in expected
    }


def test_openai_reasoning_summary_providers_support_tools():
    """LiteLLM sends these providers' tool calls to /v1/responses, which accepts
    function tools with reasoning on."""
    providers = [
        (model.name, provider)
        for model in built_in_models
        for provider in model.providers
        if provider.name == ModelProviderName.openai
        and provider.openai_reasoning_summary is not None
    ]

    assert providers
    for model_name, provider in providers:
        assert provider.supports_function_calling, model_name


def test_openai_direct_providers_hide_max():
    """/v1/chat/completions rejects `max`, and LiteLLM sends OpenAI calls without tools
    or a reasoning summary there."""
    for model in built_in_models:
        for provider in model.providers:
            if provider.name != ModelProviderName.openai:
                continue
            levels = provider.available_thinking_levels or {}
            assert "max" not in levels.values(), model.name


@pytest.mark.parametrize(
    "model_name",
    [ModelName.gpt_6_astra, ModelName.gpt_6_sol, ModelName.gpt_6_luna],
)
def test_gpt_6_openai_direct_hides_only_max(model_name):
    model = get_model_by_name(model_name)
    levels = {
        provider.name: provider.available_thinking_levels or {}
        for provider in model.providers
    }
    openrouter_levels = levels[ModelProviderName.openrouter]

    assert "max" in openrouter_levels.values()
    assert levels[ModelProviderName.openai] == {
        label: level for label, level in openrouter_levels.items() if level != "max"
    }


def test_no_empty_multimodal_mime_types():
    """Ensure that multimodal fields are self-consistent as they are interdependent"""
    for model in built_in_models:
        for provider in model.providers:
            # a multimodal model should always have mime types it supports
            if provider.multimodal_capable:
                assert provider.multimodal_mime_types is not None
                assert len(provider.multimodal_mime_types) > 0

            # a model that specifies mime types is necessarily multimodal
            if (
                provider.multimodal_mime_types is not None
                and len(provider.multimodal_mime_types) > 0
            ):
                assert provider.multimodal_capable

            # a model that supports doc extraction is necessarily multimodal
            if provider.supports_doc_extraction:
                assert provider.multimodal_capable


def test_no_reasoning_for_structured_output():
    """Test that no reasoning is returned for structured output"""
    # get all models
    for model in built_in_models:
        for provider in model.providers:
            if provider.reasoning_optional_for_structured_output is not None:
                assert provider.reasoning_capable, (
                    f"{model.name} {provider.name} has reasoning_optional_for_structured_output but is not reasoning capable. This field should only be defined for models that are reasoning capable."
                )


def test_unique_providers_per_model():
    """Test that each model can only have one entry per provider"""
    for model in built_in_models:
        provider_names = [provider.name for provider in model.providers]
        unique_provider_names = set(provider_names)

        if len(provider_names) != len(unique_provider_names):
            # Find which providers have duplicates
            provider_counts = Counter(provider_names)
            duplicates = {
                name: count for name, count in provider_counts.items() if count > 1
            }

            # Show details about duplicates
            duplicate_details = []
            for provider_name, count in duplicates.items():
                duplicate_providers = [
                    p for p in model.providers if p.name == provider_name
                ]
                model_ids = [p.model_id for p in duplicate_providers]
                duplicate_details.append(
                    f"{provider_name} (appears {count} times with model_ids: {model_ids})"
                )

            assert False, (
                f"Model {model.name} has duplicate providers:\n"
                f"Expected: 1 entry per provider\n"
                f"Found: {len(provider_names)} total entries, {len(unique_provider_names)} unique providers\n"
                f"Duplicates: {', '.join(duplicate_details)}\n"
                f"This suggests either:\n"
                f"1. A bug where the same provider is accidentally duplicated, or\n"
                f"2. Intentional design where the same provider offers different model variants\n"
                f"If this is intentional, the test should be updated to allow multiple entries per provider."
            )


class TestUserModelEntry:
    """Test cases for UserModelEntry Pydantic model"""

    def test_create_valid_user_model_entry_builtin(self):
        """Test creating a valid UserModelEntry for builtin provider"""
        entry = UserModelEntry(
            provider_type="builtin",
            provider_id="openai",
            model_id="gpt-custom",
            name="My Custom Model",
            overrides={"supports_structured_output": True},
        )

        assert entry.provider_type == "builtin"
        assert entry.provider_id == "openai"
        assert entry.model_id == "gpt-custom"
        assert entry.name == "My Custom Model"
        assert entry.overrides == {"supports_structured_output": True}

    def test_create_valid_user_model_entry_custom(self):
        """Test creating a valid UserModelEntry for custom provider"""
        entry = UserModelEntry(
            provider_type="custom",
            provider_id="MyProvider",
            model_id="custom-model",
        )

        assert entry.provider_type == "custom"
        assert entry.provider_id == "MyProvider"
        assert entry.model_id == "custom-model"
        assert entry.name is None
        assert entry.overrides is None

    def test_user_model_entry_defaults(self):
        """Test that optional fields default to None"""
        entry = UserModelEntry(
            provider_type="builtin",
            provider_id="groq",
            model_id="llama-custom",
        )

        assert entry.name is None
        assert entry.overrides is None

    def test_user_model_entry_empty_overrides(self):
        """Test that empty overrides dict is allowed"""
        entry = UserModelEntry(
            provider_type="builtin",
            provider_id="openai",
            model_id="gpt-custom",
            overrides={},
        )

        assert entry.overrides == {}

    def test_user_model_entry_invalid_override_field(self):
        """Test that unknown override fields are allowed for forward compatibility"""
        # Unknown fields should be stored in UserModelEntry (for forward compatibility)
        # They will be filtered out when applying overrides in user_model_to_provider
        entry = UserModelEntry(
            provider_type="builtin",
            provider_id="openai",
            model_id="gpt-custom",
            overrides={
                "invalid_field_that_does_not_exist": True,
                "supports_structured_output": True,
            },
        )

        # The unknown field is stored
        assert entry.overrides is not None
        assert entry.overrides["invalid_field_that_does_not_exist"] is True
        assert entry.overrides["supports_structured_output"] is True

    def test_user_model_entry_invalid_provider_type(self):
        """Test that invalid provider_type is rejected"""
        from pydantic import ValidationError

        with pytest.raises(ValidationError) as exc_info:
            UserModelEntry(
                provider_type="invalid_type",  # type: ignore
                provider_id="openai",
                model_id="gpt-custom",
            )

        assert "provider_type" in str(exc_info.value)

    def test_user_model_entry_overrides_with_valid_fields(self):
        """Test that valid override fields are accepted"""
        entry = UserModelEntry(
            provider_type="builtin",
            provider_id="openai",
            model_id="gpt-custom",
            overrides={
                "supports_structured_output": True,
                "supports_data_gen": True,
                "supports_logprobs": True,
                "supports_vision": False,
            },
        )

        assert entry.overrides is not None
        assert entry.overrides["supports_structured_output"] is True
        assert entry.overrides["supports_data_gen"] is True
        assert entry.overrides["supports_logprobs"] is True
        assert entry.overrides["supports_vision"] is False

    def test_user_model_entry_cannot_override_name_or_model_id(self):
        """Test that 'name' and 'model_id' in overrides are stored but filtered during application

        Note: UserModelEntry now allows any keys in overrides for forward compatibility.
        The filtering to prevent overriding 'name' and 'model_id' happens in user_model_to_provider.
        This test verifies that unknown fields are stored at the entry level.
        """
        # These should be allowed at the UserModelEntry level (for forward compatibility)
        entry = UserModelEntry(
            provider_type="builtin",
            provider_id="openai",
            model_id="gpt-custom",
            overrides={"name": "Different Name", "model_id": "different-model"},
        )

        # The overrides are stored
        assert entry.overrides is not None
        assert entry.overrides["name"] == "Different Name"
        assert entry.overrides["model_id"] == "different-model"


def _decision_model_providers() -> list[tuple[str, KilnModelProvider]]:
    return [
        (model.name, provider)
        for model in built_in_models
        if model.model_type == MODEL_TYPE_DECISION
        for provider in model.providers
    ]


@pytest.mark.parametrize("model", built_in_models, ids=lambda m: m.name)
def test_built_in_model_type_is_known(model: KilnModel):
    assert model.model_type in {MODEL_TYPE_LLM, MODEL_TYPE_DECISION}


@pytest.mark.parametrize("model", built_in_models, ids=lambda m: m.name)
def test_model_type_is_decision_exactly_when_run_by_jev(model: KilnModel):
    adapters = {provider.adapter for provider in model.providers}
    if model.model_type == MODEL_TYPE_DECISION:
        assert adapters == {ModelAdapterId.jev}
    else:
        assert ModelAdapterId.jev not in adapters


def test_model_type_defaults_to_llm():
    model = KilnModel(family="gpt", name="m", friendly_name="M", providers=[])
    assert model.model_type == MODEL_TYPE_LLM


def test_model_type_accepts_unrecognised_value():
    model = KilnModel.model_validate(
        {
            "family": "gpt",
            "name": "m",
            "friendly_name": "M",
            "providers": [],
            "model_type": "embedding_v9",
        }
    )
    assert model.model_type == "embedding_v9"


def test_jev_entry_declares_no_logprobs():
    """`supports_logprobs=False` on the shipped entry is what keeps Jev out of G-Eval.

    The V2 judge's guard and the model dropdown's `requires_logprobs` filter both read it
    from this entry, and Jev answers with its own probabilities rather than logprobs, so a
    G-Eval run against it would fail late with "No logprobs found for output".
    `supports_data_gen` is pinned alongside it: it is what keeps Jev, which cannot generate
    text, out of the synthetic data-gen model list.
    """
    provider = built_in_models_from_provider(
        ModelProviderName.typesafe, ModelName.jev_1_13
    )

    assert provider is not None
    assert provider.supports_logprobs is False
    assert provider.supports_data_gen is False


@pytest.mark.parametrize(
    "model_name,provider",
    [
        pytest.param(name, provider, id=f"{name}-{provider.name.value}")
        for name, provider in _decision_model_providers()
    ],
)
def test_decision_model_entries_declare_what_they_cannot_do(
    model_name: str, provider: KilnModelProvider
):
    """Every decision-model entry pins the flags that keep it out of the features it
    cannot serve: G-Eval (logprobs), synthetic data gen (text) and tool use."""
    assert provider.supports_logprobs is False, model_name
    assert provider.supports_data_gen is False, model_name
    assert provider.supports_function_calling is False, model_name
    assert provider.supports_structured_output is True, model_name
    assert provider.structured_output_mode == StructuredOutputMode.json_schema


def test_decision_model_slugs_are_pinned():
    """An OpenRouter `~...-latest` alias would change the model under a saved eval."""
    for model_name, provider in _decision_model_providers():
        assert provider.model_id is not None, model_name
        assert not provider.model_id.startswith("~"), model_name
        assert not provider.model_id.endswith(":free"), model_name


def test_built_in_models_adapter_matches_provider():
    """TypeSafe AI entries are always served by the Jev adapter. OpenRouter entries use it
    only for decision models; every other provider runs through LiteLLM."""
    for model in built_in_models:
        for provider in model.providers:
            if provider.name == ModelProviderName.typesafe:
                allowed = {ModelAdapterId.jev}
            elif provider.name == ModelProviderName.openrouter:
                allowed = {ModelAdapterId.jev, ModelAdapterId.litellm}
            else:
                allowed = {ModelAdapterId.litellm}
            assert provider.adapter in allowed, (
                f"{model.name} / {provider.name} has adapter {provider.adapter}"
            )


def test_judge_models_with_thinking_levels_default_to_reasoning():
    """Judge-tagged models that support thinking levels must default to a reasoning level.

    The V2 LLM judge runner builds its run config without a thinking_level, so the
    adapter falls back to the provider's default_thinking_level. A default of "none"
    means the judge never reasons.
    """
    for model in built_in_models:
        for provider in model.providers:
            if not provider.suggested_for_evals:
                continue
            if provider.available_thinking_levels is None:
                continue
            assert provider.default_thinking_level not in (None, "none"), (
                f"{model.name} / {provider.name} is suggested_for_evals and supports "
                f"thinking levels, but default_thinking_level is "
                f"{provider.default_thinking_level!r}. Judge models must default to a "
                f'reasoning level ("medium" when offered, else "low").'
            )


@pytest.mark.parametrize("model_name,provider_name", PRERELEASE_CHAT_MODELS)
def test_prerelease_chat_models_exist(model_name, provider_name):
    model = get_model_by_name(ModelName(model_name))
    provider = next(
        (p for p in model.providers if p.name == ModelProviderName(provider_name)),
        None,
    )
    assert provider is not None, f"{model_name} has no {provider_name} provider"


def test_cloudflare_model_ids_are_workers_ai_ids():
    """Cloudflare ids go to the API verbatim, so they must be bare @cf/ ids."""
    cloudflare_providers = [
        provider
        for model in built_in_models
        for provider in model.providers
        if provider.name == ModelProviderName.cloudflare
    ]
    assert cloudflare_providers
    for provider in cloudflare_providers:
        assert provider.model_id is not None
        assert provider.model_id.startswith("@cf/"), provider.model_id


@pytest.mark.parametrize(
    "model_id,expected_levels,expected_default",
    [
        # Each set is drawn from the model's `supported_efforts` in Cloudflare's
        # catalog; Cloudflare silently remaps any other value. `none` is left out
        # where the model still returns reasoning with it.
        (
            "@cf/deepseek-ai/deepseek-v4.1-flash-1017",
            {"Off": "none", "Low": "low", "High": "high", "Max": "max"},
            "high",
        ),
        (
            "@cf/deepseek-ai/deepseek-v4-pro-0813",
            {"Low": "low", "High": "high", "Max": "max"},
            "high",
        ),
        (
            "@cf/deepseek-ai/deepseek-v4-flash-0731",
            {"Low": "low", "High": "high", "Max": "max"},
            "high",
        ),
        (
            "@cf/zai-org/glm-5.3",
            {"Low": "low", "High": "high", "Max": "max"},
            "max",
        ),
        (
            "@cf/zai-org/glm-5.3-flash",
            {"Low": "low", "High": "high", "Max": "max"},
            "max",
        ),
        (
            "@cf/zai-org/glm-5.2",
            {"High": "high", "Max": "max"},
            "max",
        ),
        (
            "@cf/moonshotai/kimi-k2.6",
            {"Off": "none", "High": "high"},
            "high",
        ),
        (
            "@cf/qwen/qwen3.8-27b",
            {"Low": "low", "Medium": "medium", "Extra High": "xhigh"},
            "xhigh",
        ),
    ],
)
def test_cloudflare_thinking_levels(model_id, expected_levels, expected_default):
    provider = next(
        p
        for model in built_in_models
        for p in model.providers
        if p.name == ModelProviderName.cloudflare and p.model_id == model_id
    )
    # Adaptive-reasoning models stay False: a run with no reasoning would otherwise fail.
    assert not provider.reasoning_capable
    assert provider.available_thinking_levels == expected_levels
    assert provider.default_thinking_level == expected_default


@pytest.mark.parametrize(
    "model_id,expected_levels,expected_default,expected_allowed_params",
    [
        # Not in LiteLLM's bundled model map, so reasoning_effort must be whitelisted.
        # No Extra High: Fireworks accepts "xhigh" but reasons no longer than "high".
        (
            "accounts/fireworks/models/muse-spark-open",
            {"Low": "low", "Medium": "medium", "High": "high"},
            "medium",
            ["reasoning_effort"],
        ),
        # Thinking-only: Fireworks rejects "none", and no effort reasons as long as "max".
        # No Medium: Fireworks accepts "medium" but it reasons the same as "high".
        (
            "accounts/fireworks/models/glm-5p3-flash",
            {"Low": "low", "High": "high", "Max": "max"},
            "max",
            None,
        ),
    ],
)
def test_fireworks_thinking_levels(
    model_id, expected_levels, expected_default, expected_allowed_params
):
    provider = next(
        p
        for model in built_in_models
        for p in model.providers
        if p.name == ModelProviderName.fireworks_ai and p.model_id == model_id
    )
    assert provider.available_thinking_levels == expected_levels
    assert provider.default_thinking_level == expected_default
    assert provider.litellm_allowed_openai_params == expected_allowed_params


@pytest.mark.parametrize("model", built_in_models, ids=lambda m: m.name)
def test_agent_notes_and_tags_follow_rules(model: KilnModel):
    assert_valid_note(model.agent_notes)
    assert_valid_tags(model.tags, MODEL_TAGS)
    for provider in model.providers:
        assert_valid_tags(provider.tags, PROVIDER_ENTRY_TAGS)


@pytest.mark.parametrize(
    "model",
    [m for m in built_in_models if m.agent_notes is not None],
    ids=lambda m: m.name,
)
def test_model_note_format(model: KilnModel):
    assert model.agent_notes is not None
    assert_note_format(
        model.agent_notes,
        MODEL_NOTE_LABELS,
        ("Description:", "Lineup:"),
    )
    lines = model.agent_notes.split("\n")
    assert lines[0].startswith("Description:"), (
        f"{model.name}: first line must start with 'Description:'"
    )


@pytest.mark.parametrize("model", built_in_models, ids=lambda m: m.name)
def test_superseded_by_iff_not_current(model: KilnModel):
    if model.agent_notes is None:
        return
    # Revision 3: skip fully-deprecated models (all provider entries deprecated).
    if all(getattr(p, "deprecated", False) for p in model.providers):
        return
    lines = model.agent_notes.split("\n")
    has_superseded = any(line.startswith("Superseded by:") for line in lines)
    has_same_weights = any(line.startswith("Same weights:") for line in lines)
    is_current = "current" in model.tags
    if is_current:
        assert not has_superseded, (
            f"{model.name}: a current model must not have a 'Superseded by:' line"
        )
    else:
        # Revision 2: a serving variant of a current model has Same weights:
        # instead of Superseded by:.
        assert has_superseded or has_same_weights, (
            f"{model.name}: a non-current model with a note must have"
            " a 'Superseded by:' or 'Same weights:' line"
        )


@pytest.mark.parametrize(
    "tag",
    [tag for tag, info in MODEL_TAGS.items() if info.kind == TagKind.set],
    ids=lambda t: t,
)
def test_set_tag_limits(tag: str):
    info = MODEL_TAGS[tag]
    assert info.max_models is not None
    count = sum(1 for m in built_in_models if tag in m.tags)
    assert count <= info.max_models, (
        f"Tag {tag!r} is on {count} models, exceeding its limit of {info.max_models}"
    )


@pytest.mark.parametrize(
    "model",
    [m for m in built_in_models if "recommended" in m.tags],
    ids=lambda m: m.name,
)
def test_recommended_is_current(model: KilnModel):
    assert "current" in model.tags, (
        f"{model.name}: tagged 'recommended' but not 'current'"
    )


@pytest.mark.parametrize(
    "model",
    [m for m in built_in_models if m.tags],
    ids=lambda m: m.name,
)
def test_tagged_models_have_notes(model: KilnModel):
    assert model.agent_notes is not None, (
        f"{model.name}: has tags {model.tags} but agent_notes is None"
    )


@pytest.mark.parametrize(
    "model",
    [
        m
        for m in built_in_models
        if m.providers and all(getattr(p, "deprecated", False) for p in m.providers)
    ],
    ids=lambda m: m.name,
)
def test_fully_deprecated_models_have_no_tags(model: KilnModel):
    assert model.tags == [], (
        f"{model.name}: all provider entries are deprecated but tags={model.tags}"
    )


@pytest.mark.parametrize(
    "model",
    [m for m in built_in_models if m.agent_notes is not None],
    ids=lambda m: m.name,
)
def test_note_has_no_banned_time_words(model: KilnModel):
    import re

    assert model.agent_notes is not None
    for word in BANNED_NOTE_WORDS:
        pattern = re.compile(r"\b" + re.escape(word) + r"\b", re.IGNORECASE)
        assert not pattern.search(model.agent_notes), (
            f"{model.name}: agent_notes contains banned time-relative word {word!r}"
        )


# Models that predate the agent-notes backfill and were left without a note on
# purpose. Never add to it: every model added later needs at least the
# Description: and Lineup: lines, so a new entry without a note fails
# test_live_models_have_notes. A listed model that later gets a note or is
# fully deprecated can stay listed; the exemption then has no effect.
MODELS_WITHOUT_NOTES: frozenset[ModelName] = frozenset(
    {
        ModelName.gpt_5_2_chat,
        ModelName.gpt_5_1,
        ModelName.gpt_5,
        ModelName.gpt_5_mini,
        ModelName.gpt_5_nano,
        ModelName.gpt_4_1,
        ModelName.gpt_4_1_mini,
        ModelName.gpt_4_1_nano,
        ModelName.gpt_4o,
        ModelName.gpt_4o_mini,
        ModelName.gpt_o4_mini_low,
        ModelName.gpt_o4_mini_medium,
        ModelName.gpt_o4_mini_high,
        ModelName.gpt_o3_low,
        ModelName.gpt_o3_medium,
        ModelName.gpt_o3_high,
        ModelName.gpt_o3_mini_low,
        ModelName.gpt_o3_mini_medium,
        ModelName.gpt_o3_mini_high,
        ModelName.gpt_oss_120b,
        ModelName.gpt_oss_20b,
        ModelName.gpt_o1_low,
        ModelName.gpt_o1_medium,
        ModelName.gpt_o1_high,
        ModelName.claude_opus_4_1,
        ModelName.claude_sonnet_4_5,
        ModelName.claude_4_5_haiku,
        ModelName.gemini_2_5_pro,
        ModelName.gemini_2_5_flash,
        ModelName.gemini_2_5_flash_lite,
        ModelName.gemini_2_0_flash,
        ModelName.gemini_2_0_flash_lite,
        ModelName.nemotron_3_nano,
        ModelName.llama_4_maverick,
        ModelName.llama_4_scout,
        ModelName.llama_3_3_70b,
        ModelName.llama_3_2_90b,
        ModelName.llama_3_2_11b,
        ModelName.llama_3_2_3b,
        ModelName.llama_3_2_1b,
        ModelName.llama_3_1_405b,
        ModelName.llama_3_1_70b,
        ModelName.llama_3_1_8b,
        ModelName.mistral_large,
        ModelName.mistral_medium_3_1,
        ModelName.mistral_small_3,
        ModelName.mistral_nemo,
        ModelName.phi_4,
        ModelName.phi_4_mini,
        ModelName.phi_3_5,
        ModelName.gemma_3n_4b,
        ModelName.gemma_3n_2b,
        ModelName.gemma_3_27b,
        ModelName.gemma_3_12b,
        ModelName.gemma_3_4b,
        ModelName.gemma_3_1b,
        ModelName.gemma_3_0p27b,
        ModelName.gemma_2_27b,
        ModelName.gemma_2_9b,
        ModelName.gemma_2_2b,
        ModelName.mixtral_8x7b,
        ModelName.deepseek_3_1_terminus,
        ModelName.deepseek_3_1,
        ModelName.deepseek_r1_0528,
        ModelName.deepseek_r1_0528_distill_qwen3_8b,
        ModelName.deepseek_3,
        ModelName.deepseek_r1,
        ModelName.deepseek_r1_distill_qwen_32b,
        ModelName.deepseek_r1_distill_llama_70b,
        ModelName.deepseek_r1_distill_qwen_14b,
        ModelName.deepseek_r1_distill_llama_8b,
        ModelName.deepseek_r1_distill_qwen_7b,
        ModelName.deepseek_r1_distill_qwen_1p5b,
        ModelName.dolphin_2_9_8x22b,
        ModelName.qwen_3_next_80b_a3b,
        ModelName.qwen_3_235b_a22b_2507,
        ModelName.qwen_3_235b_a22b,
        ModelName.qwen_3_235b_a22b_2507_no_thinking,
        ModelName.qwen_3_235b_a22b_no_thinking,
        ModelName.qwen_3_32b,
        ModelName.qwen_3_32b_no_thinking,
        ModelName.qwen_3_30b_a3b_2507,
        ModelName.qwen_3_30b_a3b,
        ModelName.qwen_3_30b_a3b_2507_no_thinking,
        ModelName.qwen_3_30b_a3b_no_thinking,
        ModelName.qwen_3_14b,
        ModelName.qwen_3_14b_no_thinking,
        ModelName.qwen_3_8b,
        ModelName.qwen_3_8b_no_thinking,
        ModelName.qwen_3_4b,
        ModelName.qwen_3_4b_no_thinking,
        ModelName.qwen_3_1p7b,
        ModelName.qwen_3_1p7b_no_thinking,
        ModelName.qwen_3_0p6b,
        ModelName.qwen_3_vl_235b_a22b_no_thinking,
        ModelName.qwen_3_vl_32b_no_thinking,
        ModelName.qwen_3_vl_30b_a3b_no_thinking,
        ModelName.qwen_3_vl_8b_no_thinking,
        ModelName.qwen_3_vl_235b_a22b,
        ModelName.qwen_3_vl_32b,
        ModelName.qwen_3_vl_30b,
        ModelName.qwen_3_vl_8b,
        ModelName.qwen_3_vl_4b,
        ModelName.qwen_3_vl_2b,
        ModelName.qwq_32b,
        ModelName.qwen_2p5_vl_72b,
        ModelName.qwen_2p5_vl_32b,
        ModelName.qwen_2p5_vl_7b,
        ModelName.qwen_2p5_vl_3b,
        ModelName.qwen_2p5_72b,
        ModelName.qwen_2p5_14b,
        ModelName.qwen_2p5_7b,
        ModelName.glm_4_6,
        ModelName.glm_4_5v,
        ModelName.glm_4_5,
        ModelName.glm_4_5_air,
        ModelName.glm_z1_9b_0414,
        ModelName.kimi_k2_thinking,
        ModelName.kimi_k2_0905,
        ModelName.kimi_k2,
        ModelName.bytedance_seed_oss_36b,
        ModelName.jev_1_13,
        ModelName.xing_4_0_29b_a4b,
        ModelName.ultramarine_1_flash,
    }
)


def _is_live(model: KilnModel) -> bool:
    return any(not p.deprecated for p in model.providers)


@pytest.mark.parametrize(
    "model",
    [m for m in built_in_models if _is_live(m) and m.name not in MODELS_WITHOUT_NOTES],
    ids=lambda m: m.name,
)
def test_live_models_have_notes(model: KilnModel):
    assert model.agent_notes is not None, (
        f"{model.name}: every new model needs agent_notes with at least"
        " Description: and Lineup: lines, and the current tag when it is the"
        " newest release at its lab's price level. See 'Agent notes and tags'"
        " in .agents/skills/claude-maintain-models/SKILL.md."
    )
