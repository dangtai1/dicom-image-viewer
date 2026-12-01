"""Three anatomical slices sharing one image and one patient LPS intersection."""

import numpy as np

from medical_viewer.rendering.scene import Scene
from medical_viewer.visualization.slice_viewer import ANATOMICAL_PLANES
from medical_viewer.visualization.mip_viewer import (
    DEFAULT_SLAB_MM, MIN_SLAB_MM, MipViewer, projection_settings,
)


class MprViewer:
    def __init__(self) -> None:
        self.viewers = {name: MipViewer(Scene(), plane=name) for name in ANATOMICAL_PLANES}
        self.image_data = None
        self._position = np.zeros(3)

    @property
    def position_lps(self) -> np.ndarray:
        return self._position.copy()

    @property
    def projection_mode(self):
        return self.viewers["axial"].projection_mode

    @property
    def slab_thickness_mm(self):
        return self.viewers["axial"].slab_thickness_mm

    @property
    def slab_max_mm(self):
        if self.image_data is None:
            return DEFAULT_SLAB_MM
        spans = np.diff(np.array(self.image_data.GetBounds()).reshape(3, 2), axis=1)
        return max(MIN_SLAB_MM, float(np.ceil(spans.max() * 10) / 10))

    def set_projection(self, mode, thickness) -> None:
        mode, thickness = projection_settings(mode, thickness, self.slab_max_mm)
        for viewer in self.viewers.values():
            viewer.set_projection(mode, thickness)

    def set_input(self, image) -> None:
        for viewer in self.viewers.values():
            viewer.set_input(image)
        self.image_data = image
        center = np.array(image.GetBounds()).reshape(3, 2).mean(axis=1)
        self._update_position(center)
        self.set_projection("slice", DEFAULT_SLAB_MM)

    def _index(self, point):
        index = [0., 0., 0.]
        self.image_data.TransformPhysicalPointToContinuousIndex(point, index)
        return np.array(index)

    def contains_lps(self, point) -> bool:
        if self.image_data is None:
            return False
        index = self._index(point)
        extent = np.array(self.image_data.GetExtent()).reshape(3, 2)
        return bool(np.all(index >= extent[:, 0] - 1e-8) and np.all(index <= extent[:, 1] + 1e-8))

    def set_position_lps(self, point) -> None:
        point = np.asarray(point, dtype=float)
        if point.shape != (3,) or not np.isfinite(point).all():
            raise ValueError("A finite three-coordinate LPS point is required")
        if self.image_data is None:
            return
        if not self.contains_lps(point):
            extent = np.array(self.image_data.GetExtent()).reshape(3, 2)
            index = np.clip(self._index(point), extent[:, 0], extent[:, 1])
            clamped = [0., 0., 0.]
            self.image_data.TransformContinuousIndexToPhysicalPoint(index, clamped)
            point = np.array(clamped)
        if not np.allclose(point, self._position, rtol=0, atol=1e-9):
            self._update_position(point)

    def _update_position(self, point) -> None:
        self._position = np.array(point, dtype=float)
        for viewer in self.viewers.values():
            viewer.set_position_lps(point)

    def plane_limits(self, name) -> tuple[float, float]:
        """Clip an LPS-axis line through the crosshair to the actual oriented volume."""
        axis = self.viewers[name].axis
        index = self._index(self._position)
        extent = np.array(self.image_data.GetExtent()).reshape(3, 2)
        matrix = self.image_data.GetPhysicalToIndexMatrix()
        low, high = -np.inf, np.inf
        for i in range(3):
            slope = matrix.GetElement(i, axis)
            if abs(slope) > 1e-12:
                ends = (extent[i] - index[i]) / slope
                low, high = max(low, min(ends)), min(high, max(ends))
        return float(self._position[axis] + low), float(self._position[axis] + high)

    def set_plane_position(self, name, position) -> None:
        position = float(position)
        if not np.isfinite(position):
            raise ValueError("Slice position must be finite")
        if self.image_data is None:
            return
        low, high = self.plane_limits(name)
        point = self._position.copy()
        point[self.viewers[name].axis] = np.clip(position, low, high)
        self.set_position_lps(point)

    def set_window_level(self, width, level) -> None:
        for viewer in self.viewers.values():
            viewer.set_window_level(width, level)

    def close(self, **_) -> None:
        for viewer in self.viewers.values():
            viewer.scene.close()
            if viewer.mapper is not None:
                viewer.mapper.RemoveAllInputConnections(0)
                viewer.mapper.GetImageReslice().RemoveAllInputConnections(0)
                viewer.actor.SetMapper(None)
            viewer.image_data = None
        self.image_data = None
