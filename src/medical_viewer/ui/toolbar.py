"""Compact tools for the independent 2D and 3D workspaces."""

from functools import partial

from trame.widgets import html, vuetify3

from medical_viewer.presets.window_level import WINDOW_LEVEL_PRESETS
from medical_viewer.presets.volume import VOLUME_PRESETS
from medical_viewer.visualization.mip_viewer import PROJECTION_MODES
from medical_viewer.visualization.volume_renderer import VOLUME_RENDER_MODES


def _tool_modes(model, options, disabled):
    with vuetify3.VBtnToggle(v_model=(model,), mandatory=True, density="compact", divided=True,
                            disabled=(disabled,), classes="tool-modes"):
        for value, label, icon in options:
            vuetify3.VBtn(label, value=value, prepend_icon=icon, size="small")


def _panel_button(label, panel, workspace, state_key, disabled, icon):
    vuetify3.VBtn(
        label, click=partial(workspace.toggle_panel, panel), prepend_icon=icon,
        variant=(f"{state_key} === '{panel}' ? 'tonal' : 'text'",),
        disabled=(disabled,), size="small",
        aria_pressed=(f"{state_key} === '{panel}'",), __properties=["aria_pressed"],
    )


def build_2d_toolbar(controller, workspace):
    disabled = "!slice_ready || dataset_busy"
    with html.Div(classes="workspace-toolbar", role="toolbar", aria_label="Công cụ 2D",
                  __properties=["role", "aria_label"]):
        vuetify3.VBtn("Overview", click=workspace.show_overview, prepend_icon="mdi-view-grid-outline",
                     variant="tonal", size="small", disabled=(disabled,))
        vuetify3.VSelect(
            label="Chế độ 2D", v_model=("projection_mode",),
            items=("projection_options", [{"title": title, "value": value} for value, title in PROJECTION_MODES.items()]),
            disabled=(disabled,), density="compact", hide_details=True, variant="outlined", classes="toolbar-select",
        )
        vuetify3.VSelect(
            label="Preset W/L", v_model=("window_level_preset",),
            items=("window_level_options", [{"title": "Tùy chỉnh", "value": ""}] + [
                {"title": name, "value": name} for name in WINDOW_LEVEL_PRESETS]),
            disabled=(disabled,), density="compact", hide_details=True, variant="outlined", classes="toolbar-select",
        )
        _tool_modes("slice_mouse_mode", (("pan", "Pan", "mdi-hand-back-right-outline"),
                    ("window_level", "W/L", "mdi-brightness-6"), ("crosshair", "Crosshair", "mdi-crosshairs")), disabled)
        vuetify3.VSpacer()
        _panel_button("Window/Level", "window", workspace, "panel_2d", disabled, "mdi-tune")
        _panel_button("MIP / Slab", "projection", workspace, "panel_2d", disabled, "mdi-layers-outline")
        _panel_button("Hướng dẫn 2D", "help", workspace, "panel_2d", disabled, "mdi-help-circle-outline")


def build_3d_toolbar(controller, workspace):
    disabled = "!volume_ready || dataset_busy || clip_busy || clip_drawing"
    with html.Div(classes="workspace-toolbar", role="toolbar", aria_label="Công cụ 3D",
                  __properties=["role", "aria_label"]):
        vuetify3.VSelect(
            label="Preset 3D", v_model=("volume_preset",), items=("volume_preset_options", list(VOLUME_PRESETS)),
            disabled=(disabled,), density="compact", hide_details=True, variant="outlined", classes="toolbar-select",
        )
        vuetify3.VSelect(
            label="Chế độ 3D", v_model=("volume_render_mode",),
            items=("volume_mode_options", [{"title": title, "value": value} for value, title in VOLUME_RENDER_MODES.items()]),
            disabled=(disabled,), density="compact", hide_details=True, variant="outlined", classes="toolbar-select",
        )
        _tool_modes("volume_mouse_mode", (("rotate", "Rotate", "mdi-rotate-3d-variant"),
                    ("pan", "Pan", "mdi-hand-back-right-outline"), ("zoom", "Zoom", "mdi-magnify"),
                    ("lasso", "Lasso", "mdi-select-free")), disabled)
        vuetify3.VBtn("Reset Camera 3D", click=controller.reset_camera, prepend_icon="mdi-camera-retake-outline",
                     size="small", variant="text", disabled=(disabled,))
        vuetify3.VSpacer()
        _panel_button("Hiển thị 3D", "appearance", workspace, "panel_3d", disabled, "mdi-palette-outline")
        _panel_button("Clipping", "clipping", workspace, "panel_3d", disabled, "mdi-content-cut")
        _panel_button("Hướng dẫn 3D", "help", workspace, "panel_3d", disabled, "mdi-help-circle-outline")
