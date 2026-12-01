"""Native acquisition or anatomical LPS slices using the shared M02 image."""

import numpy as np
from vtkmodules.vtkCommonDataModel import vtkImageData, vtkPlane
from vtkmodules.vtkFiltersSources import vtkLineSource
from vtkmodules.vtkRenderingCore import (
    vtkActor2D, vtkCoordinate, vtkImageSlice,
    vtkImageSliceMapper, vtkPolyDataMapper2D,
)
from vtkmodules.vtkRenderingImage import vtkImageResliceMapper

from medical_viewer.rendering.camera import fit_slice_camera, follow_slice_camera
from medical_viewer.rendering.scene import Scene
from medical_viewer.presets.window_level import DEFAULT_WINDOW_LEVEL
from medical_viewer.visualization.window_level import normalize_window_level

# LPS normals, camera direction and screen-up. Axial/coronal use radiological display.
ANATOMICAL_PLANES = {
    "axial": (2, (0, 0, 1), (0, -1, 0)),
    "coronal": (1, (0, 1, 0), (0, 0, 1)),
    "sagittal": (0, (-1, 0, 0), (0, 0, 1)),
}
PLANE_COLORS = {0: (1, .35, .35), 1: (.3, 1, .3), 2: (.3, .6, 1)}


class SliceViewer:
    def __init__(self, scene: Scene, *, plane: str | None = None) -> None:
        if plane is not None and plane not in ANATOMICAL_PLANES:
            raise ValueError("Unknown anatomical plane")
        self.scene = scene
        self.plane = plane
        self.axis = ANATOMICAL_PLANES[plane][0] if plane else 2
        self.position_lps = np.zeros(3)
        self.slice_step = 1.0
        self.crosshair_lines = []
        self._crosshair_actors = []
        self.image_data: vtkImageData | None = None
        if plane:
            self.mapper = vtkImageResliceMapper()
            slice_plane = vtkPlane()
            slice_plane.SetNormal(*np.eye(3)[self.axis])
            self.mapper.SetSlicePlane(slice_plane)
        else:
            self.mapper = vtkImageSliceMapper()
            self.mapper.SetOrientationToZ()
        self.mapper.SliceFacesCameraOff()
        self.mapper.SliceAtFocalPointOff()
        self.mapper.BorderOn()
        self.actor = vtkImageSlice()
        self.actor.SetMapper(self.mapper)
        self.set_window_level(*DEFAULT_WINDOW_LEVEL)
        self.actor.GetProperty().SetInterpolationTypeToNearest()
        if plane:
            self.actor.GetProperty().SetInterpolationTypeToLinear()
        self.actor.VisibilityOff()
        self.scene.renderer.AddViewProp(self.actor)
        self._base_scale = 1.0
        if plane:
            for axis in range(3):
                if axis == self.axis:
                    continue
                line = vtkLineSource()
                coordinate = vtkCoordinate()
                coordinate.SetCoordinateSystemToWorld()
                mapper = vtkPolyDataMapper2D()
                mapper.SetInputConnection(line.GetOutputPort())
                mapper.SetTransformCoordinate(coordinate)
                actor = vtkActor2D()
                actor.SetMapper(mapper)
                # A line running along one axis represents the other intersecting plane.
                actor.GetProperty().SetColor(*PLANE_COLORS[3 - self.axis - axis])
                actor.GetProperty().SetLineWidth(1)
                actor.VisibilityOff()
                self.scene.renderer.AddViewProp(actor)
                self.crosshair_lines.append(line)
                self._crosshair_actors.append(actor)

    @property
    def window_level(self) -> tuple[int, int]:
        prop = self.actor.GetProperty()
        return int(prop.GetColorWindow()), int(prop.GetColorLevel())

    def set_window_level(self, width, level) -> None:
        width, level = normalize_window_level(width, level)
        self.actor.GetProperty().SetColorWindow(width)
        self.actor.GetProperty().SetColorLevel(level)

    @property
    def slice_min(self) -> int:
        if self.plane:
            return 0
        return self.image_data.GetExtent()[4] if self.image_data is not None else 0

    @property
    def slice_max(self) -> int:
        if self.plane and self.image_data is not None:
            bounds = self.image_data.GetBounds()
            return int(np.ceil((bounds[2 * self.axis + 1] - bounds[2 * self.axis]) / self.slice_step))
        return self.image_data.GetExtent()[5] if self.image_data is not None else 0

    @property
    def slice_index(self) -> int:
        if self.plane and self.image_data is not None:
            return int(round((self.position_lps[self.axis] - self.image_data.GetBounds()[2 * self.axis]) / self.slice_step))
        return self.mapper.GetSliceNumber() if self.image_data is not None else 0

    @property
    def zoom_percent(self) -> float:
        return 100 * self._base_scale / self.scene.renderer.GetActiveCamera().GetParallelScale()

    def set_input(self, image: vtkImageData) -> None:
        if (
            not isinstance(image, vtkImageData)
            or any(size <= 0 for size in image.GetDimensions())
            or image.GetPointData().GetScalars() is None
            or image.GetPointData().GetScalars().GetNumberOfComponents() != 1
        ):
            raise ValueError("A nonempty, single-component vtkImageData is required")
        self.image_data = image
        self.mapper.SetInputData(image)
        self.mapper.UpdateInformation()
        if self.plane:
            physical_to_index = image.GetPhysicalToIndexMatrix()
            inverse_axis = np.array([physical_to_index.GetElement(r, self.axis) for r in range(3)])
            self.slice_step = float(1 / np.linalg.norm(inverse_axis))
            self.set_position_lps(np.array(image.GetBounds()).reshape(3, 2).mean(axis=1))
        else:
            self.mapper.SetSliceNumber((self.slice_min + self.slice_max) // 2)
        self.set_window_level(*DEFAULT_WINDOW_LEVEL)
        self.actor.VisibilityOn()
        self.reset_camera()

    def set_slice(self, index: int) -> int:
        if self.image_data is None:
            return 0
        index = max(self.slice_min, min(int(index), self.slice_max))
        if self.plane:
            point = self.position_lps.copy()
            bounds = self.image_data.GetBounds()
            point[self.axis] = min(bounds[2 * self.axis] + index * self.slice_step, bounds[2 * self.axis + 1])
            self.set_position_lps(point)
            return self.slice_index
        delta = index - self.slice_index
        if delta:
            self.mapper.SetSliceNumber(index)
            follow_slice_camera(self.scene.renderer, self.image_data, delta)
        return index

    def reset_camera(self) -> None:
        if self.image_data is not None:
            if not self.plane:
                self._base_scale = fit_slice_camera(self.scene.renderer, self.image_data, self.slice_index)
                return
            bounds = np.array(self.image_data.GetBounds()).reshape(3, 2)
            _, dop, up = ANATOMICAL_PLANES[self.plane]
            right = np.cross(dop, up)
            size = bounds[:, 1] - bounds[:, 0] + min(self.image_data.GetSpacing())
            width, height = np.dot(np.abs(right), size), np.dot(np.abs(up), size)
            viewport_width, viewport_height = self.scene.renderer.GetSize()
            aspect = max(viewport_width, 1) / max(viewport_height, 1)
            self._base_scale = .525 * max(height, width / aspect)
            center = bounds.mean(axis=1)
            center[self.axis] = self.position_lps[self.axis]
            camera = self.scene.renderer.GetActiveCamera()
            camera.ParallelProjectionOn()
            camera.SetFocalPoint(*center)
            camera.SetPosition(*(center - np.array(dop) * 2 * max(width, height, 1)))
            camera.SetViewUp(*up)
            camera.SetParallelScale(self._base_scale)
            self.scene.renderer.ResetCameraClippingRange()

    def set_position_lps(self, point) -> None:
        """Move an anatomical plane and its crosshair without changing pan or zoom."""
        point = np.asarray(point, dtype=float)
        if not self.plane or point.shape != (3,) or not np.isfinite(point).all():
            raise ValueError("An anatomical plane and a finite LPS point are required")
        delta = point[self.axis] - self.position_lps[self.axis]
        self.position_lps = point.copy()
        self.mapper.GetSlicePlane().SetOrigin(*self.projection_origin(point))
        if self.image_data is not None:
            camera = self.scene.renderer.GetActiveCamera()
            offset = np.eye(3)[self.axis] * delta
            camera.SetPosition(*(np.array(camera.GetPosition()) + offset))
            camera.SetFocalPoint(*(np.array(camera.GetFocalPoint()) + offset))
            bounds = self.image_data.GetBounds()
            for line, actor, axis in zip(
                self.crosshair_lines, self._crosshair_actors, (a for a in range(3) if a != self.axis),
            ):
                a, b = point.copy(), point.copy()
                a[axis], b[axis] = bounds[2 * axis:2 * axis + 2]
                line.SetPoint1(*a)
                line.SetPoint2(*b)
                actor.VisibilityOn()
            self.scene.renderer.ResetCameraClippingRange()

    def projection_origin(self, point):
        return point

    def display_to_lps(self, x: float, y: float) -> np.ndarray:
        """Intersect a display ray with the current LPS plane (VTK bottom-left pixels)."""
        if self.image_data is None or not self.plane:
            raise ValueError("Load an anatomical image before picking")
        renderer = self.scene.renderer
        endpoints = []
        for depth in (0, 1):
            renderer.SetDisplayPoint(x, y, depth)
            renderer.DisplayToWorld()
            world = np.array(renderer.GetWorldPoint())
            endpoints.append(world[:3] / world[3])
        near, far = endpoints
        delta = far - near
        return near + delta * ((self.position_lps[self.axis] - near[self.axis]) / delta[self.axis])

    def zoom(self, factor: float) -> None:
        if not np.isfinite(factor) or factor <= 0:
            raise ValueError("Zoom factor must be positive and finite")
        if self.image_data is not None:
            camera = self.scene.renderer.GetActiveCamera()
            camera.SetParallelScale(max(1e-6, camera.GetParallelScale() / factor))
