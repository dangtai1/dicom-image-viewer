"""Synchronize slider, native interaction, camera controls and remote frames."""

from collections.abc import Callable

from trame_server.state import State
from vtkmodules.vtkCommonDataModel import vtkImageData

from medical_viewer.visualization.slice_viewer import SliceViewer
from medical_viewer.presets.window_level import DEFAULT_WINDOW_LEVEL, WINDOW_LEVEL_PRESETS


class SliceController:
    def __init__(self, state: State, viewer: SliceViewer, request_render: Callable[[], None]) -> None:
        self.state = state
        self.viewer = viewer
        self._request_render = request_render
        self.state.change("slice_index")(self.set_slice)
        self.state.change("window_width", "window_level")(self.set_window_level)
        self.state.change("window_level_preset")(self.apply_window_level_preset)

    def _sync_state(self) -> None:
        with self.state:
            self.state.slice_index = self.viewer.slice_index
            self.state.slice_zoom_percent = round(self.viewer.zoom_percent, 1)
            self.state.window_width, self.state.window_level = self.viewer.window_level
            self.state.window_level_preset = next(
                (name for name, pair in WINDOW_LEVEL_PRESETS.items() if pair == self.viewer.window_level), "",
            )

    def set_image(self, image: vtkImageData) -> None:
        self.viewer.set_input(image)
        with self.state:
            self.state.slice_min = self.viewer.slice_min
            self.state.slice_max = self.viewer.slice_max
            self.state.slice_ready = True
            self.state.slice_index = self.viewer.slice_index
            self.state.slice_zoom_percent = 100
            self._sync_state()
        self._request_render()

    def set_window_level(self, window_width, window_level, **_) -> None:
        previous = self.viewer.window_level
        if self.viewer.image_data is not None and not self.state.dataset_busy:
            try:
                self.viewer.set_window_level(window_width, window_level)
            except (TypeError, ValueError, OverflowError):
                self._sync_state()
                return
        self._sync_state()
        if self.viewer.window_level != previous:
            self._request_render()

    def apply_window_level_preset(self, window_level_preset, **_) -> None:
        if isinstance(window_level_preset, str) and window_level_preset in WINDOW_LEVEL_PRESETS:
            self.set_window_level(*WINDOW_LEVEL_PRESETS[window_level_preset])
        else:
            self._sync_state()

    def adjust_window_level(self, delta_width, delta_level) -> None:
        width, level = self.viewer.window_level
        self.set_window_level(width + delta_width, level + delta_level)

    def reset_window_level(self, **_) -> None:
        self.set_window_level(*DEFAULT_WINDOW_LEVEL)

    def set_slice(self, slice_index=0, **_) -> None:
        if self.viewer.image_data is None or self.state.dataset_busy:
            self._sync_state()
            return
        try:
            index = int(slice_index)
        except (TypeError, ValueError, OverflowError):
            self._sync_state()
            return
        previous = self.viewer.slice_index
        self.viewer.set_slice(index)
        self._sync_state()
        if self.viewer.slice_index != previous:
            self._request_render()

    def step(self, delta: int) -> None:
        self.set_slice(self.viewer.slice_index + delta)

    def sync_camera(self, **_) -> None:
        self._sync_state()

    def zoom_in(self, **_) -> None:
        self._zoom(1.2)

    def zoom_out(self, **_) -> None:
        self._zoom(1 / 1.2)

    def _zoom(self, factor: float) -> None:
        if self.viewer.image_data is not None and not self.state.dataset_busy:
            self.viewer.zoom(factor)
            self._sync_state()
            self._request_render()

    def reset_camera(self, **_) -> None:
        if self.viewer.image_data is not None and not self.state.dataset_busy:
            self.viewer.reset_camera()
            self._sync_state()
            self._request_render()
