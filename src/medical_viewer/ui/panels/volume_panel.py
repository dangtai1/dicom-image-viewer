"""Independent 3D workspace with contextual appearance and clipping controls."""

from trame.widgets import html, vuetify3

from medical_viewer.ui.toolbar import build_3d_toolbar
from medical_viewer.ui.widgets.vtk_view import build_vtk_view


def _settings(controller):
    disabled = "!volume_ready || dataset_busy || clip_busy || clip_drawing"
    with html.Aside(v_show="panel_3d !== ''", classes="context-panel", aria_label="Cài đặt 3D", __properties=["aria_label"]):
        with html.Div(v_show="panel_3d === 'appearance'"):
            html.H2("Hiển thị 3D", classes="panel-title")
            vuetify3.VSlider(label="Độ đục 3D", name="Độ đục 3D", v_model=("volume_opacity",), min=0, max=1, step=.01,
                            thumb_label=True, disabled=(disabled,), hide_details=True)
            html.P("Độ đục {{ Math.round(volume_opacity * 100) }}%", classes="panel-readout")
            vuetify3.VSwitch(label="Shading 3D (Composite)", v_model=("volume_shading",),
                             disabled=(disabled + " || volume_render_mode !== 'composite'",), hide_details=True, density="compact")
            html.H3("Màu sắc", classes="panel-subtitle")
            for channel, label in (("red", "Màu đỏ 3D"), ("green", "Màu lục 3D"), ("blue", "Màu lam 3D")):
                vuetify3.VSlider(label=label, name=label, v_model=(f"volume_{channel}",), min=0, max=1, step=.01,
                                thumb_label=True, disabled=(disabled,), hide_details=True)
        with html.Div(v_show="panel_3d === 'clipping'"):
            html.H2("Freeform Clipping", classes="panel-title")
            with vuetify3.VBtnToggle(v_model=("clip_operation",), mandatory=True, divided=True, density="compact", disabled=(disabled,)):
                vuetify3.VBtn("Remove Inside", value="remove_inside", size="small",
                             aria_pressed=("clip_operation === 'remove_inside'",), __properties=["aria_pressed"])
                vuetify3.VBtn("Remove Outside", value="remove_outside", size="small",
                             aria_pressed=("clip_operation === 'remove_outside'",), __properties=["aria_pressed"])
            vuetify3.VBtn("Vẽ Lasso", click="volume_mouse_mode = 'lasso'", prepend_icon="mdi-select-free",
                         variant="tonal", size="small", classes="mt-4", disabled=(disabled,))
            html.P("Giữ chuột trái để vẽ đường bao trên ảnh, thả chuột để áp dụng. Esc để hủy.", classes="panel-hint")
            html.P("Remove Inside ẩn vùng bên trong. Remove Outside giữ vùng bên trong và ẩn phần còn lại. Đường bao áp dụng xuyên chiều sâu theo góc nhìn hiện tại.", classes="panel-hint")
            html.P("Chuyển sang Rotate để xoay ảnh rồi vẽ tiếp từ góc khác.", classes="panel-hint")
            with html.Div(classes="d-flex flex-wrap ga-2"):
                vuetify3.VBtn("Undo", click=controller.undo_clipping, prepend_icon="mdi-undo", size="small", variant="tonal",
                             disabled=(disabled + " || !clip_undo_count",), aria_label="Undo Clipping", __properties=["aria_label"])
                vuetify3.VBtn("Redo", click=controller.redo_clipping, prepend_icon="mdi-redo", size="small", variant="tonal",
                             disabled=(disabled + " || !clip_redo_count",), aria_label="Redo Clipping", __properties=["aria_label"])
            html.P("Undo {{ clip_undo_count }} · Redo {{ clip_redo_count }}", classes="panel-readout mt-3",
                   role="status", __properties=["role"])
            vuetify3.VBtn("Reset Clipping", click=controller.reset_clipping, disabled=(disabled,), variant="tonal", size="small", classes="mt-3")
            html.P("Các lần cắt cũ vẫn được giữ, nhưng đã vượt giới hạn Undo.", v_if="clip_history_limited", classes="panel-hint")
        with html.Div(v_show="panel_3d === 'help'"):
            html.H2("Thao tác 3D", classes="panel-title")
            html.P("Chuột trái: Rotate, Pan, Zoom hoặc vẽ Lasso theo công cụ đang chọn.", classes="panel-hint")
            html.P("Chuột giữa: pan. Chuột phải hoặc cuộn: zoom. Phím R: reset camera.", classes="panel-hint")
            html.P("Composite hỗ trợ Shading. MIP 3D giữ nguyên các cài đặt màu sắc và độ đục.", classes="panel-hint")
        vuetify3.VBtn("Đóng cài đặt 3D", click="panel_3d = ''", variant="text", size="small", classes="mt-4")


def build_volume_panel(viewer, controller, workspace):
    disabled = "!volume_ready || dataset_busy || clip_busy || clip_drawing"
    with html.Section(v_show="active_workspace === '3d'", classes="workspace", aria_label="3D Viewer", __properties=["aria_label"]):
        build_3d_toolbar(controller, workspace)
        vuetify3.VAlert("{{ clip_error }}", v_if="clip_error", type="error", variant="tonal", density="compact", role="alert", __properties=["role"])
        html.P("{{ clip_notice }}", v_if="clip_notice", classes="lasso-notice", role="status", __properties=["role"])
        with html.Div(classes="workspace-body"):
            with html.Div(classes="image-card volume-card"):
                with html.Div(classes="image-header"):
                    html.H2("Volume 3D", classes="image-title")
                    html.Span("Zoom {{ Math.round(volume_zoom_percent) }}%", classes="image-readout")
                    vuetify3.VSpacer()
                    for label, icon, action in (("Phóng to 3D", "mdi-magnify-plus-outline", controller.zoom_in),
                                                ("Thu nhỏ 3D", "mdi-magnify-minus-outline", controller.zoom_out)):
                        vuetify3.VBtn(icon=icon, click=action, size="x-small", variant="text", disabled=(disabled,),
                                     aria_label=label, __properties=["aria_label"])
                with html.Div(role="region", aria_label="Khung Volume 3D", tabindex=0,
                              __properties=["role", "aria_label"], classes="image-viewport"):
                    remote_view = build_vtk_view(viewer.scene.render_window, ref="volume_view", visible="visible_views.includes('volume')")
                    triggers = {name: remote_view.server.controller.trigger_name(getattr(controller, name))
                                for name in ("begin_lasso", "apply_lasso", "cancel_lasso")}
                    html.Canvas(
                        v_if="volume_mouse_mode === 'lasso' && visible_views.includes('volume') && !clip_busy",
                        classes="lasso-overlay", tabindex=0, aria_label="Vẽ đường bao Lasso 3D", __properties=["aria_label"],
                        __events=[("lasso_down", "pointerdown.stop.prevent"), ("lasso_move", "pointermove.stop.prevent"),
                                  ("lasso_up", "pointerup.stop.prevent"), ("lasso_cancel", "pointercancel.stop.prevent"),
                                  ("lasso_lost", "lostpointercapture"), ("lasso_key", "keydown.stop"),
                                  ("lasso_wheel", "wheel.stop.prevent"), ("lasso_context", "contextmenu.stop.prevent")],
                        lasso_down=(f"window.medicalLasso.start($event, trigger, '{triggers['begin_lasso']}', "
                                    f"'{triggers['apply_lasso']}', '{triggers['cancel_lasso']}')"),
                        lasso_move="window.medicalLasso.move($event)", lasso_up="window.medicalLasso.end($event)",
                        lasso_cancel="window.medicalLasso.cancel($event)", lasso_lost="window.medicalLasso.cancel($event)",
                        lasso_key="window.medicalLasso.key($event)", lasso_wheel="$event.preventDefault()",
                        lasso_context="$event.preventDefault()",
                    )
                    with html.Div(v_if="clip_busy", classes="lasso-busy", role="status", __properties=["role"],
                                  __events=[("block_wheel", "wheel.stop.prevent"), ("block_down", "pointerdown.stop.prevent")],
                                  block_wheel="$event.preventDefault()", block_down="$event.preventDefault()"):
                        vuetify3.VProgressCircular(indeterminate=True, size=28, color="light-blue-accent-2")
                        html.Span("Đang áp dụng vùng cắt…")
                    html.Div("Giữ chuột trái để vẽ · Esc để hủy", v_if="volume_mouse_mode === 'lasso' && !clip_busy",
                             classes="lasso-hint")
            _settings(controller)
    return remote_view
