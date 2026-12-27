from typing import Any

from app.audit.viewports import ViewportProfile


INVENTORY_SCRIPT = """
() => {
  const normalize = (value) => (value || "").replace(/\\s+/g, " ").trim();
  const isVisible = (element) => {
    const style = window.getComputedStyle(element);
    const rect = element.getBoundingClientRect();
    return style.display !== "none"
      && style.visibility !== "hidden"
      && Number(style.opacity) !== 0
      && rect.width > 0
      && rect.height > 0;
  };
  const accessibleName = (element) => {
    const labelledBy = element.getAttribute("aria-labelledby");
    const labelledText = labelledBy
      ? labelledBy.split(/\\s+/).map((id) => document.getElementById(id)?.innerText || "").join(" ")
      : "";
    const label = element.labels
      ? Array.from(element.labels).map((item) => item.innerText).join(" ")
      : "";
    return normalize(
      element.getAttribute("aria-label")
      || labelledText
      || label
      || element.innerText
      || element.getAttribute("alt")
      || element.getAttribute("title")
      || element.getAttribute("placeholder")
    );
  };
  const controls = Array.from(document.querySelectorAll(
    "button, a[href], input, select, textarea, [role='button'], "
    + "[role='link'], [tabindex]:not([tabindex='-1'])"
  )).filter(isVisible).map((element, index) => {
    const rect = element.getBoundingClientRect();
    const href = element instanceof HTMLAnchorElement ? new URL(element.href, location.href) : null;
    const selector = element.id
      ? "#" + CSS.escape(element.id)
      : element.tagName.toLowerCase()
        + (element.getAttribute("name")
          ? "[name='" + element.getAttribute("name").replace(/'/g, "\\'") + "']"
          : "");
    return {
      index,
      tag: element.tagName.toLowerCase(),
      role: element.getAttribute("role"),
      type: element.getAttribute("type"),
      name: accessibleName(element),
      selector,
      disabled: Boolean(element.disabled) || element.getAttribute("aria-disabled") === "true",
      href: href ? href.origin + href.pathname : null,
      targetBlank: href ? element.target === "_blank" : false,
      sameOrigin: href ? href.origin === location.origin : true,
      inForm: Boolean(element.closest("form")),
      width: Math.round(rect.width),
      height: Math.round(rect.height),
      x: Math.round(rect.x),
      right: Math.round(rect.right),
      touchTargetSmall: rect.width < 44 || rect.height < 44
    };
  });
  const root = document.documentElement;
  return {
    url: location.origin + location.pathname,
    title: document.title,
    readyState: document.readyState,
    viewport: {
      width: window.innerWidth,
      height: window.innerHeight,
      devicePixelRatio: window.devicePixelRatio
    },
    document: {
      scrollWidth: Math.max(root.scrollWidth, document.body?.scrollWidth || 0),
      clientWidth: root.clientWidth,
      scrollHeight: Math.max(root.scrollHeight, document.body?.scrollHeight || 0),
      clientHeight: root.clientHeight
    },
    controls,
    images: Array.from(document.images).filter(isVisible).map((image) => ({
      alt: normalize(image.alt),
      loaded: image.complete && image.naturalWidth > 0,
      width: Math.round(image.getBoundingClientRect().width),
      naturalWidth: image.naturalWidth
    }))
  };
}
"""


def evaluate_viewport_evidence(
    snapshot: dict[str, Any], profile: ViewportProfile
) -> list[dict[str, Any]]:
    """Turn measured browser facts into bounded, evidence-backed observations."""
    findings: list[dict[str, Any]] = []
    viewport_width = int(snapshot["viewport"]["width"])
    document_width = int(snapshot["document"]["scrollWidth"])

    if document_width > viewport_width + 1:
        findings.append(
            {
                "code": "HORIZONTAL_OVERFLOW",
                "severity": "medium",
                "confidence": "high",
                "evidence": {
                    "viewport_width": viewport_width,
                    "document_scroll_width": document_width,
                    "overflow_px": document_width - viewport_width,
                },
                "message": (
                    f"Document is {document_width - viewport_width}px wider than the viewport."
                ),
            }
        )

    controls = snapshot.get("controls", [])
    unnamed = [item for item in controls if not item.get("name")]
    if unnamed:
        findings.append(
            {
                "code": "UNNAMED_INTERACTIVE_CONTROLS",
                "severity": "medium",
                "confidence": "high",
                "evidence": {
                    "count": len(unnamed),
                    "selectors": [item["selector"] for item in unnamed[:20]],
                },
                "message": "Visible interactive controls have no detectable accessible name.",
            }
        )

    if profile.touch:
        small_targets = [item for item in controls if item.get("touchTargetSmall")]
        if small_targets:
            findings.append(
                {
                    "code": "SMALL_TOUCH_TARGETS",
                    "severity": "low",
                    "confidence": "high",
                    "evidence": {
                        "heuristic_minimum_px": 44,
                        "count": len(small_targets),
                        "selectors": [item["selector"] for item in small_targets[:20]],
                    },
                    "message": "Some controls are smaller than the 44px touch-target heuristic.",
                }
            )

    broken_images = [item for item in snapshot.get("images", []) if not item.get("loaded")]
    if broken_images:
        findings.append(
            {
                "code": "BROKEN_VISIBLE_IMAGES",
                "severity": "low",
                "confidence": "high",
                "evidence": {
                    "count": len(broken_images),
                    "alt_texts": [item.get("alt", "") for item in broken_images[:20]],
                },
                "message": "One or more visible images did not load successfully.",
            }
        )

    return findings


async def collect_current_page_evidence(page: Any, profile: ViewportProfile) -> dict[str, Any]:
    """Collect DOM evidence from an already-open, network-isolated Playwright page.

    This function does not navigate, click controls, submit forms or mutate the target.
    """
    await page.set_viewport_size({"width": profile.width, "height": profile.height})
    snapshot = await page.evaluate(INVENTORY_SCRIPT)
    snapshot["profile"] = {
        "name": profile.name,
        "category": profile.category,
        "width": profile.width,
        "height": profile.height,
        "touch": profile.touch,
    }
    snapshot["findings"] = evaluate_viewport_evidence(snapshot, profile)
    return snapshot
