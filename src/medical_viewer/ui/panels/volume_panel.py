"""Direct 3D view with its own transfer-function and camera controls."""

from trame.widgets import html, vuetify3

from medical_viewer.presets.volume import VOLUME_PRESETS
from medical_viewer.ui.widgets.vtk_view import build_vtk_view
from medical_viewer.visualization.volume_renderer import VOLUME_RENDER_MODES


def build_volume_panel(viewer, controller):
    disabled = "!volume_ready || dataset_busy"
    with vuetify3.VCard(variant="outlined"):
        with vuetify3.VCardText(classes="pa-3"):
            with html.Div(classes="d-flex align-center justify-space-between mb-2"):
                html.H3("Volume 3D", classes="text-h6")
                html.Span(
                    "Zoom {{ Math.round(volume_zoom_percent) }}%", v_if="volume_ready",
                    role="status", __properties=["role"], classes="text-caption",
                )
            with html.Div(classes="d-flex flex-wrap ga-2 mb-2"):
                vuetify3.VSelect(
                    label="Preset 3D", v_model=("volume_preset",),
                    items=("volume_preset_options", list(VOLUME_PRESETS)),
                    disabled=(disabled,), hide_details=True, density="compact",
                    style="min-width: 140px;",
                )
                vuetify3.VSelect(
                    label="Chuột trái 3D", v_model=("volume_mouse_mode",),
                    items=("volume_mouse_options", [{"title": name.title(), "value": name}
                                                    for name in ("rotate", "pan", "zoom", "clip")]),
                    disabled=(disabled,), hide_details=True, density="compact",
                    style="min-width: 140px;",
                )
                vuetify3.VSelect(
                    label="Chế độ 3D", v_model=("volume_render_mode",),
                    items=("volume_mode_options", [{"title": title, "value": value}
                                                   for value, title in VOLUME_RENDER_MODES.items()]),
                    disabled=(disabled,), hide_details=True, density="compact",
                    style="min-width: 140px;",
                )
            vuetify3.VSlider(
                label="Độ đục 3D", name="Độ đục 3D", v_model=("volume_opacity",),
                min=0, max=1, step=.01, thumb_label=True,
                disabled=(disabled,), hide_details=True,
            )
            html.P(
                "Độ đục {{ Math.round(volume_opacity * 100) }}% · 0%: trong suốt · 100%: độ đục preset",
                role="status", __properties=["role"], classes="text-caption",
            )
            vuetify3.VSwitch(
                label="Shading 3D (Composite)", v_model=("volume_shading",),
                disabled=(disabled + " || volume_render_mode !== 'composite'",),
                hide_details=True, density="compact",
            )
            with html.Div(classes="d-flex flex-wrap ga-1 mb-2"):
                for label, callback in (("Phóng to", controller.zoom_in),
                                        ("Thu nhỏ", controller.zoom_out),
                                        ("Reset Camera", controller.reset_camera)):
                    vuetify3.VBtn(
                        label, click=callback, size="x-small", variant="tonal",
                        aria_label=f"{label} 3D", __properties=["aria_label"],
                        disabled=(disabled,),
                    )
            vuetify3.VSwitch(label="Clipping Plane", v_model=("clip_enabled",), disabled=(disabled,), hide_details=True, density="compact")
            with html.Div(v_if="clip_enabled"):
                vuetify3.VSelect(label="Hướng cắt LPS", v_model=("clip_orientation",), items=("clip_orientations", ["Axial", "Coronal", "Sagittal"]), disabled=(disabled,), hide_details=True, density="compact")
                vuetify3.VSlider(label="Vị trí cắt (mm)", name="Vị trí cắt (mm)", v_model=("clip_position",), min=("clip_min",), max=("clip_max",), step=.1, disabled=(disabled + " || clip_min === clip_max",), hide_details=True)
                html.P("LPS {{ clip_orientation }}: {{ Number(clip_position).toFixed(2) }} mm", classes="text-caption", role="status", __properties=["role"])
                vuetify3.VSwitch(label="Invert Clipping", v_model=("clip_inverted",), disabled=(disabled,), hide_details=True, density="compact")
                html.P("Giữ phía tọa độ LPS lớn hơn hoặc bằng vị trí cắt; Invert giữ phía nhỏ hơn. Chọn Clip ở Chuột trái 3D, kéo lên tăng vị trí, kéo xuống giảm.", classes="text-caption")
            vuetify3.VBtn("Reset Clipping", click=controller.reset_clipping, disabled=(disabled,), size="x-small", classes="mb-2")
            with html.Div(
                role="region", aria_label="Khung Volume 3D", tabindex=0,
                __properties=["role", "aria_label"],
                style="height: clamp(220px, 28vh, 320px); position: relative; background: #000;",
            ):
                remote_view = build_vtk_view(viewer.scene.render_window, ref="volume_view")
                html.Div(
                    "Nạp CT series để xem Volume 3D.", v_if="!volume_ready",
                    style="position: absolute; inset: 0; display: grid; place-items: center; color: #aaa; pointer-events: none;",
                )
            with vuetify3.VExpansionPanels(classes="mt-2"):
                with vuetify3.VExpansionPanel():
                    vuetify3.VExpansionPanelTitle("Màu sắc 3D")
                    with vuetify3.VExpansionPanelText():
                        html.P("Sắc màu áp dụng trên bảng màu của preset.", classes="text-caption mb-2")
                        for channel, label in (("red", "Màu đỏ 3D"), ("green", "Màu lục 3D"),
                                               ("blue", "Màu lam 3D")):
                            vuetify3.VSlider(
                                label=label, name=label, v_model=(f"volume_{channel}",),
                                min=0, max=1, step=.01, thumb_label=True,
                                disabled=(disabled,), hide_details=True,
                            )
            html.P(
                "Chuột trái: chế độ đã chọn · Chuột giữa: pan · Chuột phải/cuộn: zoom",
                classes="text-caption text-medium-emphasis mt-2",
            )
    return remote_view
