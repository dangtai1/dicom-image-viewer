"""Remote rendering sends server-rendered images instead of voxel data."""

from trame.widgets.vtk import VtkRemoteView


def build_vtk_view(render_window, *, ref="axial_view", visible=None) -> VtkRemoteView:
    return VtkRemoteView(
        render_window,
        ref=ref,
        v_if=visible,
        interactive_ratio=1,
        still_ratio=1,
        interactive_quality=80,
        still_quality=100,
        style="position: absolute; inset: 0; width: 100%; height: 100%;",
    )
