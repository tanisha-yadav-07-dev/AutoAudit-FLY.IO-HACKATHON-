from app.audit.interaction_policy import classify_control_for_testing


def test_destructive_controls_require_explicit_approval() -> None:
    result = classify_control_for_testing(
        {"selector": "button#delete", "name": "Delete account", "type": "button"},
        disposable_environment=True,
    )
    assert result["decision"] == "requires_explicit_action_approval"


def test_form_submission_is_not_run_against_live_target() -> None:
    result = classify_control_for_testing(
        {"selector": "button#submit", "name": "Continue", "type": "submit", "inForm": True},
        disposable_environment=False,
    )
    assert result["decision"] == "requires_disposable_test_environment"


def test_external_navigation_is_skipped() -> None:
    result = classify_control_for_testing(
        {
            "selector": "a#external",
            "name": "External",
            "href": "https://other.example",
            "sameOrigin": False,
        },
        disposable_environment=True,
    )
    assert result["decision"] == "skip"
