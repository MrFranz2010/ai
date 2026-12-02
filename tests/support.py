"""Assertions shared by the desktop and the hosted suites.

Both branches ship the same pages and the same browser code. Keeping these
checks in one file means a feature is described once instead of twice, with
the wording drifting apart.
"""

from urllib.request import urlopen

THEMES = (
    "nuclear", "midnight", "sand", "focus", "search", "studio",
)
PAGES = ("/", "/hub", "/globe")


def fetch_text(base_url, path):
    with urlopen(f"{base_url}{path}") as response:
        return response.read().decode("utf-8")


def assert_theme_pages(case, base_url):
    """Every page carries the registry; the home offers a single picker."""
    for path in PAGES:
        with case.subTest(path=path):
            page = fetch_text(base_url, path)
        case.assertIn("/theme.js", page)
        if path == "/":
            case.assertIn('id="theme-swatches"', page)
            case.assertNotIn('id="theme-select"', page)
            continue
        for theme in THEMES:
            case.assertIn(f'value="{theme}"', page)


def assert_globe_features(case, base_url):
    """The globe keeps the layers and the tools both branches promise."""
    script = fetch_text(base_url, "/globe.js")
    for marker in (
        "focusSatellite",
        "projectedPins",
        "Tocca un nome per seguirlo",
        "setRadarFrame",
        "drawPins",
        "Chiedi a NOKK di questo punto",
        "maxzoom: 7",
        "RADAR_REFRESH_MS",
        "syncMapPadding",
        "mapInset",
        "scheduleResize",
        "lastCenter",
    ):
        case.assertIn(marker, script)
