"""Three linked anatomical images with shared W/L and independent cameras."""

from functools import partial

from trame.widgets import html, vuetify3

from medical_viewer.ui.widgets.controls import build_window_level_controls
from medical_viewer.ui.widgets.vtk_view import build_vtk_view
from medical_viewer.visualization.mip_viewer import MIN_SLAB_MM, PROJECTION_MODES
from medical_viewer.ui.panels.volume_panel import build_volume_panel

ORIENTATION_LABELS = {
    "axial": ("A", "P", "R", "L"),
    "coronal": ("S", "I", "R", "L"),
    "sagittal": ("S", "I", "A", "P"),
}


def build_mpr_panel(mpr, controller, volume_renderer, volume_controller):
    views = {}
    with vuetify3.VCard(variant="outlined", classes="mb-3"):
        with vuetify3.VCardText():
            html.H2("MPR / MIP — Ba mặt phẳng giải phẫu", classes="text-h6 mb-3")
            with html.Div(classes="d-flex align-center flex-wrap ga-3 mb-3"):
                vuetify3.VSelect(
                    label="Chế độ hiển thị", v_model=("projection_mode",),
                    items=("projection_options", [{"title": title, "value": mode}
                                                  for mode, title in PROJECTION_MODES.items()]),
                    disabled=("!slice_ready || dataset_busy",), hide_details=True,
                    density="compact", style="min-width: 180px;",
                )
                vuetify3.VSlider(
                    label="Độ dày Slab (mm)", name="Độ dày Slab (mm)",
                    v_model=("slab_thickness_mm",), min=MIN_SLAB_MM,
                    max=("slab_max_mm",), step=.1, thumb_label=True,
                    disabled=("!slice_ready || dataset_busy || projection_mode !== 'slab_mip'",),
                    hide_details=True, style="min-width: 240px;",
                )
                html.Span(
                    "{{ slab_thickness_mm.toFixed(1) }} mm", v_if="projection_mode === 'slab_mip'",
                    role="status", __properties=["role"], classes="text-body-2",
                )
            html.P(
                "MIP chiếu theo hướng của từng khung. Crosshair giữ vị trí tham chiếu, không biểu thị độ sâu điểm sáng nhất.",
                v_if="projection_mode !== 'slice'", classes="text-caption text-medium-emphasis mb-3",
            )
            build_window_level_controls(controller.reset_window_level, crosshair=True)
            html.P(
                "LPS (mm): L {{ mpr_position_lps[0].toFixed(2) }} · P {{ mpr_position_lps[1].toFixed(2) }} · S {{ mpr_position_lps[2].toFixed(2) }}",
                v_if="slice_ready", role="status", __properties=["role"],
            )
            html.P(
                "Crosshair: chọn chế độ rồi bấm/kéo trên ảnh · Cuộn: đổi vị trí mặt phẳng · Chuột giữa: pan · Chuột phải: zoom",
                classes="text-caption text-medium-emphasis mt-2",
            )
            html.P(
                "Window/Level: kéo ngang đổi WW (4 HU/pixel), kéo lên tăng WL (2 HU/pixel).",
                classes="text-caption text-medium-emphasis",
            )
    with vuetify3.VRow():
        for name, viewer in mpr.viewers.items():
            title = name.title()
            with vuetify3.VCol(cols=12, md=6):
                with vuetify3.VCard(variant="outlined"):
                    with vuetify3.VCardText(classes="pa-3"):
                        html.H3(title, classes="text-h6 mb-2")
                        html.P(
                            "{{ " + name + "_position.toFixed(2) }} mm · Zoom {{ Math.round(" + name + "_zoom_percent) }}%",
                            v_if="slice_ready", role="status", __properties=["role"],
                            classes="text-caption mb-2",
                        )
                        with html.Div(classes="d-flex flex-wrap ga-1 mb-2"):
                            for label, callback in (
                                ("Phóng to", partial(controller.zoom_plane, name, 1.2)),
                                ("Thu nhỏ", partial(controller.zoom_plane, name, 1 / 1.2)),
                                ("Reset Camera", partial(controller.reset_plane_camera, name)),
                            ):
                                vuetify3.VBtn(
                                    label, click=callback, size="x-small", variant="tonal",
                                    aria_label=f"{label} {title}", __properties=["aria_label"],
                                    disabled=("!slice_ready || dataset_busy",),
                                )
                        with html.Div(
                            role="region", aria_label=f"Khung ảnh {title}", tabindex=0,
                            __properties=["role", "aria_label"],
                            style="height: clamp(220px, 28vh, 320px); position: relative; background: #000;",
                        ):
                            views[name] = build_vtk_view(viewer.scene.render_window, ref=f"{name}_view")
                            for text, position in zip(
                                ORIENTATION_LABELS[name],
                                ("top: 4px; left: 50%;", "bottom: 4px; left: 50%;",
                                 "top: 50%; left: 4px;", "top: 50%; right: 4px;"),
                            ):
                                html.Span(text, style=f"position: absolute; {position} color: #fff; pointer-events: none;")
                            html.Div(
                                "Nạp CT series để xem MPR.", v_if="!slice_ready",
                                style="position: absolute; inset: 0; display: grid; place-items: center; color: #aaa; pointer-events: none;",
                            )
                        vuetify3.VSlider(
                            label=f"Vị trí {title} (mm)", name=f"Vị trí {title} (mm)",
                            v_model=(f"{name}_position",), min=(f"{name}_min",),
                            max=(f"{name}_max",), step=0,
                            disabled=(f"!slice_ready || dataset_busy || {name}_max - {name}_min < 1e-8",), hide_details=True,
                            classes="mt-3",
                        )
        with vuetify3.VCol(cols=12, md=6):
            views["volume"] = build_volume_panel(volume_renderer, volume_controller)
    return views
