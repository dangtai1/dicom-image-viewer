"""Maximum-intensity slabs on the existing anatomical slice pipeline."""

import numpy as np

from medical_viewer.visualization.slice_viewer import SliceViewer

PROJECTION_MODES = {
    "slice": "Slice",
    "full_mip": "Full Volume MIP",
    "slab_mip": "Thin Slab MIP",
}
DEFAULT_SLAB_MM = 10.0
MIN_SLAB_MM = 0.1


def projection_settings(mode, thickness, maximum):
    if not isinstance(mode, str) or mode not in PROJECTION_MODES:
        raise ValueError("Unknown Slice/MIP mode")
    thickness = float(thickness)
    if not np.isfinite(thickness):
        raise ValueError("Slab thickness must be finite millimetres")
    return mode, round(max(MIN_SLAB_MM, min(thickness, maximum)), 1)


class MipViewer(SliceViewer):
    def __init__(self, scene, *, plane):
        self.projection_mode = "slice"
        self.slab_thickness_mm = DEFAULT_SLAB_MM
        super().__init__(scene, plane=plane)
        self.mapper.SetSlabTypeToMax()
        self.mapper.SetSlabSampleFactor(2)

    def set_input(self, image) -> None:
        super().set_input(image)
        self.set_projection("slice", DEFAULT_SLAB_MM)

    def set_projection(self, mode, thickness) -> None:
        mode, thickness = projection_settings(mode, thickness, float("inf"))
        self.projection_mode, self.slab_thickness_mm = mode, thickness
        self._configure_projection()

    def set_position_lps(self, point) -> None:
        super().set_position_lps(point)
        self._configure_projection()

    def projection_origin(self, point):
        if self.projection_mode == "full_mip" and self.image_data is not None:
            return np.array(self.image_data.GetBounds()).reshape(3, 2).mean(axis=1)
        return point

    def _configure_projection(self) -> None:
        if self.image_data is None:
            return
        origin = self.projection_origin(self.position_lps)
        thickness = 0.0
        if self.projection_mode == "full_mip":
            low, high = self.image_data.GetBounds()[2 * self.axis:2 * self.axis + 2]
            # Anchor full-volume sampling to the volume, independent of crosshair depth.
            origin[self.axis] = (low + high) / 2
            thickness = high - low
        elif self.projection_mode == "slab_mip":
            thickness = self.slab_thickness_mm
        self.mapper.GetSlicePlane().SetOrigin(*origin)
        self.mapper.SetSlabThickness(thickness)
        # VTK's permutation fast path can select nearest-neighbour interpolation
        # from the 2D output grid even though intermediate slab samples are fractional.
        # Keep linear interpolation for every physical sample in a MIP ray.
        self.mapper.GetImageReslice().SetOptimization(self.projection_mode == "slice")
        # Restrict MIP rays to voxel-center bounds rather than replicated border voxels.
        self.mapper.SetBorder(self.projection_mode == "slice")
        self.scene.renderer.ResetCameraClippingRange()
