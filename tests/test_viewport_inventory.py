from app.audit.browser_inventory import evaluate_viewport_evidence
from app.audit.viewports import VIEWPORT_PROFILES


def test_viewport_matrix_covers_desktop_tablet_and_mobile() -> None:
    categories = {profile.category for profile in VIEWPORT_PROFILES}
    assert categories == {"desktop", "tablet", "mobile"}
    mobile_widths = [
        profile.width for profile in VIEWPORT_PROFILES if profile.category == "mobile"
    ]
    assert min(mobile_widths) == 320


def test_overflow_is_reported_with_measured_evidence() -> None:
    profile = next(item for item in VIEWPORT_PROFILES if item.name == "mobile-standard")
    snapshot = {
        "viewport": {"width": 360, "height": 800},
        "document": {"scrollWidth": 412},
        "controls": [],
        "images": [],
    }
    findings = evaluate_viewport_evidence(snapshot, profile)
    assert findings[0]["code"] == "HORIZONTAL_OVERFLOW"
    assert findings[0]["evidence"]["overflow_px"] == 52


def test_desktop_does_not_apply_touch_target_heuristic() -> None:
    profile = next(item for item in VIEWPORT_PROFILES if item.name == "desktop-standard")
    snapshot = {
        "viewport": {"width": 1280, "height": 800},
        "document": {"scrollWidth": 1280},
        "controls": [{"name": "Save", "selector": "button#save", "touchTargetSmall": True}],
        "images": [],
    }
    assert evaluate_viewport_evidence(snapshot, profile) == []
