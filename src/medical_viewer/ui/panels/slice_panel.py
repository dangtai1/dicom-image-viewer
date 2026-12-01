"""Axial image, slice slider and camera controls."""

from trame.widgets import html, vuetify3

from medical_viewer.ui.widgets.vtk_view import build_vtk_view
from medical_viewer.ui.widgets.controls import build_window_level_controls


def build_slice_panel(render_window, *, zoom_in, zoom_out, reset_camera, reset_window_level):
    with vuetify3.VCard(variant="outlined"):
        with vuetify3.VCardText(classes="pa-4"):
            with html.Div(classes="d-flex align-center justify-space-between mb-3"):
                html.H2("Axial", classes="text-h6")
                html.Span(
                    "Lát {{ slice_index - slice_min + 1 }} / {{ slice_max - slice_min + 1 }}",
                    v_if="slice_ready", role="status", __properties=["role"], classes="text-body-2",
                )
            with html.Div(classes="d-flex align-center flex-wrap ga-2 mb-3"):
                vuetify3.VBtn(
                    "Phóng to", click=zoom_in, variant="tonal", size="small",
                    disabled=("!slice_ready || dataset_busy",),
                )
                vuetify3.VBtn(
                    "Thu nhỏ", click=zoom_out, variant="tonal", size="small",
                    disabled=("!slice_ready || dataset_busy",),
                )
                vuetify3.VBtn(
                    "Reset Camera", click=reset_camera, variant="tonal", size="small",
                    disabled=("!slice_ready || dataset_busy",),
                )
                html.Span(
                    "Zoom {{ Math.round(slice_zoom_percent) }}%", v_if="slice_ready",
                    role="status", __properties=["role"], classes="text-caption ml-2",
                )
            build_window_level_controls(reset_window_level)
            with html.Div(
                role="region", aria_label="Khung ảnh Axial", tabindex=0,
                __properties=["role", "aria_label"],
                style="height: min(64vh, 720px); min-height: 360px; position: relative; background: #000;",
            ):
                remote_view = build_vtk_view(render_window)
                html.Div(
                    "Nạp một CT series để xem lát cắt.", v_if="!slice_ready",
                    style="position: absolute; inset: 0; display: flex; align-items: center; justify-content: center; color: #aaa; pointer-events: none;",
                )
            vuetify3.VSlider(
                label="Lát cắt", name="Lát cắt", v_model=("slice_index",),
                min=("slice_min",), max=("slice_max",), step=1,
                disabled=("!slice_ready || dataset_busy",),
                hide_details=True, classes="mt-4",
            )
            html.P(
                "Cuộn: đổi lát · Chuột trái: chế độ đã chọn · Chuột giữa: pan · Chuột phải: zoom",
                classes="text-caption text-medium-emphasis mt-3",
            )
            html.P(
                "Window/Level: kéo ngang đổi WW (4 HU/pixel), kéo lên tăng WL (2 HU/pixel).",
                classes="text-caption text-medium-emphasis mt-1",
            )
    return remote_view
