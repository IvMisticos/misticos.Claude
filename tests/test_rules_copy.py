import pytest
from rules_copy import with_model_names


@pytest.mark.parametrize(
    ("tier", "name"),
    [("cheap", "Haiku"), ("fast", "Sonnet"), ("strong", "Opus"), ("lead", "Fable")],
)
def test_names_the_model_behind_each_tier(tier: str, name: str) -> None:
    assert with_model_names(f"Ask the {tier} model.") == f"Ask {name}."


def test_names_models_whatever_the_case() -> None:
    assert (
        with_model_names("The Cheap Model, then THE FAST MODEL") == "Haiku, then Sonnet"
    )


def test_leaves_other_wording_alone() -> None:
    text = "Use a cheap model or the cheaper model."
    assert with_model_names(text) == text
