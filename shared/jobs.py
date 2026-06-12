"""Canonical jobs — the SINGLE source of truth for job names.

Any job-name string literal elsewhere in the repo is a bug. Job names are
exactly the 17 rows of the Cowork labor_hours.csv seed; PRODUCT_URLS holds
the demo-safe PartsGeek product URLs from retail_parts.csv (the only URLs
the monitor is ever allowed to fetch).
"""

UNMAPPED = "unmapped"

CANONICAL_JOBS: list[str] = [
    "Front brake pads (per axle)",
    "Brake rotors (pair)",
    "Synthetic oil change",
    "Engine air filter",
    "Cabin air filter",
    "Engine flush",
    "Fuel system flush",
    "Coolant flush",
    "Transmission flush",
    "Battery replacement",
    "Spark plugs (4-cyl)",
    "Serpentine belt",
    "Alternator",
    "Wheel alignment",
    "Tire rotation",
    "Control arm replacement",
    "Struts / shocks (pair)",
]

# Part-based jobs -> PartsGeek product URLs (from retail_parts.csv source_url).
# Service-only jobs (flushes, alignment, rotation, oil change) have no parts URLs.
PRODUCT_URLS: dict[str, list[str]] = {
    "Front brake pads (per axle)": [
        "https://www.partsgeek.com/39zpsh4-honda-civic-brake-pad-set.html",
        "https://www.partsgeek.com/hpx1s4s-honda-civic-brake-pad-set.html",
        "https://www.partsgeek.com/5njd3pm-honda-civic-brake-pad-set.html",
    ],
    "Brake rotors (pair)": [
        "https://www.partsgeek.com/1cm9bs3-honda-civic-brake-rotor.html",
        "https://www.partsgeek.com/xv641y5-honda-civic-brake-rotor.html",
        "https://www.partsgeek.com/2363hth-honda-civic-brake-rotor.html",
    ],
    "Engine air filter": [
        "https://www.partsgeek.com/bmcnsvl-honda-civic-air-filter.html",
        "https://www.partsgeek.com/vt6k9cl-honda-civic-air-filter.html",
        "https://www.partsgeek.com/49qd197-honda-civic-air-filter.html",
    ],
    "Cabin air filter": [
        "https://www.partsgeek.com/bp6hg5p-honda-civic-cabin-air-filter.html",
        "https://www.partsgeek.com/p6h9nvd-honda-civic-cabin-air-filter.html",
        "https://www.partsgeek.com/x9127hn-honda-civic-cabin-air-filter.html",
    ],
    "Spark plugs (4-cyl)": [
        "https://www.partsgeek.com/j5pkgl8-honda-civic-spark-plug.html",
        "https://www.partsgeek.com/31yfstz-honda-civic-spark-plug-set.html",
        "https://www.partsgeek.com/bd2xmk9-honda-civic-spark-plug-set.html",
    ],
    "Serpentine belt": [
        "https://www.partsgeek.com/fgssb8f-honda-civic-accessory-drive-belt.html",
    ],
    "Alternator": [
        "https://www.partsgeek.com/8816r3q-honda-civic-alternator.html",
        "https://www.partsgeek.com/tzwb3by-honda-civic-alternator.html",
        "https://www.partsgeek.com/8rzq5g6-honda-civic-alternator.html",
    ],
    "Battery replacement": [
        "https://www.partsgeek.com/xkdvrff-honda-civic-battery.html",
    ],
    "Control arm replacement": [
        "https://www.partsgeek.com/6w93jsd-honda-civic-control-arm.html",
        "https://www.partsgeek.com/q867mmn-honda-civic-control-arm-and-ball-joint-assembly.html",
        "https://www.partsgeek.com/nwzt982-honda-civic-control-arm-and-ball-joint-kit.html",
    ],
    "Struts / shocks (pair)": [
        "https://www.partsgeek.com/2y8nyvk-honda-civic-strut-assembly.html",
        "https://www.partsgeek.com/znc4lw6-honda-civic-strut-assembly.html",
        "https://www.partsgeek.com/4d4mcg7-honda-civic-strut-and-coil-spring-assembly-set.html",
    ],
}

_BY_FOLDED = {j.casefold(): j for j in CANONICAL_JOBS}


def normalize_job(raw: str) -> str:
    """Map a raw job string to its canonical name, or UNMAPPED. Never guesses."""
    return _BY_FOLDED.get(raw.strip().casefold(), UNMAPPED)
