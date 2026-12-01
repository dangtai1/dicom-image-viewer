"""2D overview and expanded planes share cameras, input and controls."""

from functools import partial

from trame.widgets import html, vuetify3

from medical_viewer.ui.toolbar import build_2d_toolbar
from medical_viewer.ui.widgets.vtk_view import build_vtk_view
from medical_viewer.visualization.mip_viewer import MIN_SLAB_MM
from medical_viewer.visualization.window_level import WINDOW_WIDTH_RANGE, WINDOW_LEVEL_RANGE

ORIENTATION_LABELS = {"axial": ("A", "P", "R", "L"), "coronal": ("S", "I", "R", "L"), "sagittal": ("S", "I", "A", "P")}


def _settings(controller, workspace):
    with html.Aside(v_show="panel_2d !== ''", classes="context-panel", aria_label="Cài đặt 2D", __properties=["aria_label"]):
        with html.Div(v_show="panel_2d === 'window'"):
            html.H2("Window / Level", classes="panel-title")
            for label, key, limits in (("Window Width (WW)", "window_width", WINDOW_WIDTH_RANGE),
                                       ("Window Level (WL)", "window_level", WINDOW_LEVEL_RANGE)):
                vuetify3.VSlider(label=label, name=label, v_model=(key,), min=limits[0], max=limits[1], step=1,
                                thumb_label=True, hide_details=True, disabled=("dataset_busy",))
            html.P("WW {{ window_width }} · WL {{ window_level }} HU", classes="panel-readout")
            vuetify3.VBtn("Reset Window/Level", click=controller.reset_window_level, variant="tonal", size="small", disabled=("dataset_busy",))
        with html.Div(v_show="panel_2d === 'projection'"):
            html.H2("MIP / Slab", classes="panel-title")
            html.P("Chọn Full MIP hoặc Thin Slab MIP trên toolbar.", classes="panel-hint")
            vuetify3.VSlider(label="Độ dày Slab (mm)", name="Độ dày Slab (mm)", v_model=("slab_thickness_mm",),
                            min=MIN_SLAB_MM, max=("slab_max_mm",), step=.1, thumb_label=True, hide_details=True,
                            disabled=("dataset_busy || projection_mode !== 'slab_mip'",))
            html.P("{{ slab_thickness_mm.toFixed(1) }} mm", v_if="projection_mode === 'slab_mip'", classes="panel-readout")
            html.P("MIP chiếu theo hướng của từng khung. Crosshair giữ vị trí tham chiếu, không biểu thị độ sâu điểm sáng nhất.", classes="panel-hint")
        with html.Div(v_show="panel_2d === 'help'"):
            html.H2("Thao tác 2D", classes="panel-title")
            html.P("Cuộn: đổi lát cắt. Chuột giữa: pan. Chuột phải: zoom.", classes="panel-hint")
            html.P("Chọn Crosshair rồi bấm hoặc kéo trên ảnh để đồng bộ ba mặt phẳng.", classes="panel-hint")
            html.P("W/L: kéo ngang đổi WW, kéo dọc đổi WL. Nhấp đúp tiêu đề khung để phóng lớn hoặc về Overview.", classes="panel-hint")
        vuetify3.VBtn("Đóng cài đặt 2D", click="panel_2d = ''", variant="text", size="small", classes="mt-4")


def build_mpr_panel(mpr, controller, workspace):
    views = {}
    disabled = "!slice_ready || dataset_busy"
    with html.Section(v_show="active_workspace === '2d'", classes="workspace", aria_label="2D Viewer", __properties=["aria_label"]):
        build_2d_toolbar(controller, workspace)
        with html.Div(classes="workspace-body"):
            with html.Div(classes=("mpr_layout === 'overview' ? 'image-grid overview' : 'image-grid expanded'",)):
                for name, viewer in mpr.viewers.items():
                    title = name.title()
                    with html.Div(
                        v_show=f"mpr_layout === 'overview' || mpr_layout === '{name}'",
                        classes=(f"'image-card plane-{name}' + (active_plane === '{name}' ? ' active-plane' : '')",),
                        focusin=partial(workspace.focus_plane, name),
                        mousedown=partial(workspace.focus_plane, name),
                    ):
                        toggle = lambda _name=name: workspace.show_overview() if workspace.state.mpr_layout == _name else workspace.expand_plane(_name)
                        with html.Div(classes="image-header", dblclick=toggle):
                            html.H2(title, classes="image-title")
                            html.Span("{{ Math.round(" + name + "_zoom_percent) }}%", classes="image-readout")
                            vuetify3.VSpacer()
                            for label, icon, action in (
                                (f"Phóng to {title}", "mdi-magnify-plus-outline", partial(controller.zoom_plane, name, 1.2)),
                                (f"Thu nhỏ {title}", "mdi-magnify-minus-outline", partial(controller.zoom_plane, name, 1 / 1.2)),
                                (f"Reset Camera {title}", "mdi-camera-retake-outline", partial(controller.reset_plane_camera, name)),
                            ):
                                vuetify3.VBtn(icon=icon, click=action, size="x-small", variant="text", disabled=(disabled,),
                                             aria_label=label, __properties=["aria_label"])
                            vuetify3.VBtn(
                                icon=("mpr_layout === 'overview' ? 'mdi-arrow-expand' : 'mdi-arrow-collapse'",),
                                click=toggle, size="x-small", variant="text", disabled=(disabled,),
                                aria_label=(f"mpr_layout === 'overview' ? 'Phóng lớn {title}' : 'Overview từ {title}'",),
                                __properties=["aria_label"],
                            )
                        with html.Div(role="region", aria_label=f"Khung ảnh {title}", tabindex=0,
                                      __properties=["role", "aria_label"], classes="image-viewport"):
                            views[name] = build_vtk_view(viewer.scene.render_window, ref=f"{name}_view",
                                                         visible=f"visible_views.includes('{name}')")
                            for text, position in zip(ORIENTATION_LABELS[name],
                                ("top: 6px; left: 50%;", "bottom: 6px; left: 50%;", "top: 50%; left: 8px;", "top: 50%; right: 8px;")):
                                html.Span(text, classes="orientation-label", style=f"position: absolute; {position}")
                        with html.Div(classes="slice-position"):
                            vuetify3.VSlider(name=f"Vị trí {title} (mm)", aria_label=f"Vị trí {title} (mm)",
                                            __properties=["aria_label"], v_model=(f"{name}_position",), min=(f"{name}_min",),
                                            max=(f"{name}_max",), step=0, hide_details=True, density="compact",
                                            disabled=(f"{disabled} || {name}_max - {name}_min < 1e-8",))
                            html.Span("{{ " + name + "_position.toFixed(1) }} mm", classes="image-readout")
            _settings(controller, workspace)
    return views
