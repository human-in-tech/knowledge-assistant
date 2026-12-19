import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_llm_provider_is_normalized_and_rejects_unknown_names():
    assert Settings(_env_file=None, llm_provider=" GEMINI ").llm_provider == "gemini"

    with pytest.raises(ValidationError, match="LLM_PROVIDER"):
        Settings(_env_file=None, llm_provider="openroutr")


def test_blank_embedding_revision_is_treated_as_unset():
    assert Settings(_env_file=None, embedding_model_revision="  ").embedding_model_revision is None


def test_application_mode_defaults_to_read_only_and_rejects_unknown_values():
    assert Settings(_env_file=None).app_mode == "demo"
    assert Settings(_env_file=None, app_mode="local").app_mode == "local"

    with pytest.raises(ValidationError, match="app_mode"):
        Settings(_env_file=None, app_mode="public")
