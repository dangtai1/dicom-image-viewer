"""Application display presets as (Window Width, Window Level), in HU."""

WINDOW_LEVEL_PRESETS = {
    "Brain": (80, 40),
    "Bone": (2000, 500),
    "Soft Tissue": (400, 40),
    "CTA": (700, 200),
}
DEFAULT_WINDOW_LEVEL = WINDOW_LEVEL_PRESETS["Soft Tissue"]
