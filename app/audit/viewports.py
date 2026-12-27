from dataclasses import dataclass


@dataclass(frozen=True)
class ViewportProfile:
    name: str
    category: str
    width: int
    height: int
    touch: bool


VIEWPORT_PROFILES = (
    ViewportProfile("desktop-large", "desktop", 1440, 900, False),
    ViewportProfile("desktop-standard", "desktop", 1280, 800, False),
    ViewportProfile("tablet-landscape", "tablet", 1024, 768, True),
    ViewportProfile("tablet-portrait", "tablet", 768, 1024, True),
    ViewportProfile("mobile-large", "mobile", 390, 844, True),
    ViewportProfile("mobile-standard", "mobile", 360, 800, True),
    ViewportProfile("mobile-small", "mobile", 320, 720, True),
)
