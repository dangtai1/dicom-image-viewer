"""Patient browser and full-width image viewer."""

from trame.ui.vuetify3 import VAppLayout
from trame.widgets import html, vuetify3
from trame_server.core import Server

from medical_viewer.ui.panels.settings_panel import build_settings_panel
from medical_viewer.ui.panels.mpr_panel import build_mpr_panel
from medical_viewer.ui.panels.patient_panel import build_patient_panel
from medical_viewer.ui.panels.volume_panel import build_volume_panel


def build_layout(server: Server, *, open_callback, refresh_callback, browse_callback,
                 load_callback, mpr, controller,
                 volume_renderer, volume_controller, workspace):
    with VAppLayout(server) as layout:
        with vuetify3.VAppBar(color="#111827", flat=True, height=48):
            vuetify3.VBtn(
                "Danh sách bệnh nhân", v_show="!patient_browser_visible", click=browse_callback,
                disabled=("dataset_busy || clip_busy || clip_drawing",), prepend_icon="mdi-arrow-left",
            )
            with vuetify3.VTabs(
                v_show="!patient_browser_visible", model_value=("active_workspace",),
                update_modelValue=(workspace.select_workspace, "[$event]"),
                disabled=("dataset_busy || clip_busy || clip_drawing",), color="light-blue-accent-2", density="compact",
            ):
                vuetify3.VTab("2D Viewer", value="2d", prepend_icon="mdi-view-grid-outline")
                vuetify3.VTab("3D Viewer", value="3d", prepend_icon="mdi-cube-outline")

        with vuetify3.VMain():
            with html.Div(v_show="patient_browser_visible", classes="pa-4"):
                build_patient_panel(open_callback=open_callback, refresh_callback=refresh_callback)
            with vuetify3.VThemeProvider(theme="dark", with_background=True,
                                        v_show="!patient_browser_visible", classes="viewer-shell"):
                build_settings_panel(load_callback=load_callback)
                remote_views = build_mpr_panel(mpr, controller, workspace)
                remote_views["volume"] = build_volume_panel(volume_renderer, volume_controller, workspace)

    return layout, remote_views
