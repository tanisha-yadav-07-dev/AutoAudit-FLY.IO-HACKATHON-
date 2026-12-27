import re
from typing import Any
from urllib.parse import urlsplit


HIGH_IMPACT_TERMS = re.compile(
    r"\b(delete|remove|pay|purchase|subscribe|send|book|checkout|publish|"
    r"approve|transfer|invite|cancel|logout|reset|refund|submit)\b",
    re.IGNORECASE,
)


def classify_control_for_testing(
    control: dict[str, Any],
    *,
    disposable_environment: bool,
    explicitly_approved_actions: set[str] | None = None,
) -> dict[str, str]:
    """Plan an interaction; never clicks or submits a control itself."""
    explicitly_approved_actions = explicitly_approved_actions or set()
    selector = str(control.get("selector", "unknown"))
    name = str(control.get("name", ""))
    href = control.get("href")

    if isinstance(href, str):
        parsed = urlsplit(href)
        if parsed.scheme not in {"http", "https"}:
            return {
                "selector": selector,
                "decision": "skip",
                "reason": "Non-web navigation is not automated.",
            }
        if parsed.netloc and control.get("sameOrigin") is False:
            return {
                "selector": selector,
                "decision": "skip",
                "reason": "External navigation is outside the approved target scope.",
            }

    if HIGH_IMPACT_TERMS.search(name):
        if selector not in explicitly_approved_actions:
            return {
                "selector": selector,
                "decision": "requires_explicit_action_approval",
                "reason": (
                    "Control label suggests a potentially destructive or consequential action."
                ),
            }

    if control.get("inForm") or str(control.get("type", "")).lower() == "submit":
        if not disposable_environment:
            return {
                "selector": selector,
                "decision": "requires_disposable_test_environment",
                "reason": "Form submission can create or modify application data.",
            }

    if not disposable_environment:
        return {
            "selector": selector,
            "decision": "inventory_only",
            "reason": "Interactive actions are not executed against a live environment.",
        }

    return {
        "selector": selector,
        "decision": "sandbox_candidate",
        "reason": (
            "Eligible for a controlled test after a synthetic test account "
            "and action policy are configured."
        ),
    }
