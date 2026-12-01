"""Shared M04 display controls for the native slice panel and the MPR workspace."""

from trame.widgets import html, vuetify3

from medical_viewer.presets.window_level import WINDOW_LEVEL_PRESETS
from medical_viewer.visualization.window_level import WINDOW_WIDTH_RANGE, WINDOW_LEVEL_RANGE


def build_window_level_controls(reset_window_level, *, crosshair=False):
    mouse_options = [{"title": "Pan", "value": "pan"},
                     {"title": "Window/Level", "value": "window_level"}]
    if crosshair:
        mouse_options.append({"title": "Crosshair", "value": "crosshair"})
    with html.Div(classes="d-flex align-center flex-wrap ga-3 mb-3"):
        vuetify3.VSelect(
            label="Preset Window/Level", v_model=("window_level_preset",),
            items=("window_level_options", [{"title": "Tùy chỉnh", "value": ""}] + [
                {"title": name, "value": name} for name in WINDOW_LEVEL_PRESETS
            ]),
            disabled=("!slice_ready || dataset_busy",),
            hide_details=True, density="compact", style="min-width: 180px;",
        )
        vuetify3.VSelect(
            label="Kéo chuột trái", v_model=("slice_mouse_mode",),
            items=("slice_mouse_options", mouse_options),
            disabled=("!slice_ready || dataset_busy",),
            hide_details=True, density="compact", style="min-width: 180px;",
        )
        vuetify3.VBtn(
            "Reset Window/Level", click=reset_window_level, variant="tonal", size="small",
            disabled=("!slice_ready || dataset_busy",),
        )
    vuetify3.VSlider(
        label="Window Width (WW)", name="Window Width (WW)", v_model=("window_width",),
        min=WINDOW_WIDTH_RANGE[0], max=WINDOW_WIDTH_RANGE[1], step=1,
        disabled=("!slice_ready || dataset_busy",),
        thumb_label=True, hide_details=True,
    )
    vuetify3.VSlider(
        label="Window Level (WL)", name="Window Level (WL)", v_model=("window_level",),
        min=WINDOW_LEVEL_RANGE[0], max=WINDOW_LEVEL_RANGE[1], step=1,
        disabled=("!slice_ready || dataset_busy",),
        thumb_label=True, hide_details=True,
    )
    html.P(
        "WW {{ window_width }} HU · WL {{ window_level }} HU",
        role="status", __properties=["role"], classes="text-body-2 mb-3",
    )
