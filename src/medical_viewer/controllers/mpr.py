"""Link MPR interaction and shared M04 controls through physical LPS positions."""

import numpy as np

from medical_viewer.controllers.slice import SliceController
from medical_viewer.rendering.interaction import configure_slice_interaction


class MprController(SliceController):
    def __init__(self, state, mpr, request_render):
        self.mpr = mpr
        super().__init__(state, mpr.viewers["axial"], request_render)
        state.change("projection_mode", "slab_thickness_mm")(self.set_projection)
        for name, viewer in mpr.viewers.items():
            state.change(f"{name}_position")(
                lambda _name=name, **values: self.set_plane_position(_name, values[f"{_name}_position"]),
            )
            configure_slice_interaction(
                viewer.scene.interactor, viewer.scene.renderer,
                on_wheel=lambda delta, _name=name: self.step_plane(_name, delta),
                on_end=self.sync_camera,
                window_level_enabled=lambda: state.slice_mouse_mode == "window_level",
                on_window_level=self.adjust_window_level,
                on_reset_window_level=self.reset_window_level,
                position_enabled=lambda: state.slice_mouse_mode == "crosshair",
                on_position=lambda x, y, _name=name: self.pick_position(_name, x, y),
            )

    def _sync_state(self) -> None:
        self.mpr.set_window_level(*self.viewer.window_level)
        with self.state:
            super()._sync_state()
            self.state.projection_mode = self.mpr.projection_mode
            self.state.slab_thickness_mm = self.mpr.slab_thickness_mm
            self.state.slab_max_mm = self.mpr.slab_max_mm
            if self.mpr.image_data is not None:
                point = self.mpr.position_lps
                self.state.mpr_position_lps = point.tolist()
                for name, viewer in self.mpr.viewers.items():
                    low, high = self.mpr.plane_limits(name)
                    self.state[f"{name}_position"] = float(point[viewer.axis])
                    self.state[f"{name}_min"] = low
                    self.state[f"{name}_max"] = high
                    self.state[f"{name}_step"] = viewer.slice_step
                    self.state[f"{name}_zoom_percent"] = round(viewer.zoom_percent, 1)

    def set_projection(self, projection_mode, slab_thickness_mm, **_) -> None:
        before = self.mpr.projection_mode, self.mpr.slab_thickness_mm
        if self.mpr.image_data is not None and not self.state.dataset_busy:
            try:
                self.mpr.set_projection(projection_mode, slab_thickness_mm)
            except (TypeError, ValueError, OverflowError):
                self._sync_state()
                return
        self._sync_state()
        if (self.mpr.projection_mode, self.mpr.slab_thickness_mm) != before:
            self._request_render()

    def set_image(self, image) -> None:
        self.mpr.set_input(image)
        with self.state:
            self.state.slice_ready = True
            self.state.slice_min = self.viewer.slice_min
            self.state.slice_max = self.viewer.slice_max
            self._sync_state()
        self._request_render()

    def set_plane_position(self, name, position) -> None:
        before = self.mpr.position_lps
        if self.mpr.image_data is not None and not self.state.dataset_busy:
            try:
                self.mpr.set_plane_position(name, position)
            except (TypeError, ValueError, OverflowError):
                self._sync_state()
                return
        self._sync_state()
        if not np.array_equal(before, self.mpr.position_lps):
            self._request_render()

    def set_position_lps(self, point) -> None:
        before = self.mpr.position_lps
        if self.mpr.image_data is not None and not self.state.dataset_busy:
            try:
                self.mpr.set_position_lps(point)
            except (TypeError, ValueError, OverflowError):
                self._sync_state()
                return
        self._sync_state()
        if not np.array_equal(before, self.mpr.position_lps):
            self._request_render()

    def set_slice(self, slice_index=0, **_) -> None:
        if self.mpr.image_data is None:
            return
        try:
            index = max(self.viewer.slice_min, min(int(slice_index), self.viewer.slice_max))
        except (TypeError, ValueError, OverflowError):
            self._sync_state()
            return
        # The legacy axial index is a rounded readout of a continuous LPS plane.
        # Do not snap a crosshair pick when that derived state is synchronized.
        if index == self.viewer.slice_index:
            return
        position = self.viewer.image_data.GetBounds()[4] + index * self.viewer.slice_step
        self.set_plane_position("axial", position)

    def step_plane(self, name, delta) -> None:
        viewer = self.mpr.viewers[name]
        self.set_plane_position(name, self.mpr.position_lps[viewer.axis] + delta * viewer.slice_step)

    def pick_position(self, name, x, y) -> None:
        if self.mpr.image_data is not None and not self.state.dataset_busy:
            point = self.mpr.viewers[name].display_to_lps(x, y)
            if self.mpr.contains_lps(point):
                self.set_position_lps(point)

    def zoom_plane(self, name, factor) -> None:
        if self.mpr.image_data is not None and not self.state.dataset_busy:
            self.mpr.viewers[name].zoom(factor)
            self._sync_state()
            self._request_render()

    def reset_plane_camera(self, name) -> None:
        if self.mpr.image_data is not None and not self.state.dataset_busy:
            self.mpr.viewers[name].reset_camera()
            self._sync_state()
            self._request_render()
