"""Direct GPU volume rendering of the shared HU image, without a surface mesh."""

import numpy as np
import vtkmodules.vtkRenderingVolumeOpenGL2  # Register the OpenGL volume mapper backend.
from vtkmodules.vtkCommonDataModel import vtkImageData
from vtkmodules.vtkRenderingCore import vtkVolume, vtkVolumeProperty
from vtkmodules.vtkRenderingVolume import vtkGPUVolumeRayCastMapper

from medical_viewer.presets.volume import DEFAULT_VOLUME_PRESET, VOLUME_PRESETS
from medical_viewer.rendering.clipping import ClippingManager
from medical_viewer.rendering.transfer_function import build_transfer_functions

VOLUME_RENDER_MODES = {"composite": "Composite", "mip": "MIP 3D"}


class VolumeRenderer:
    def __init__(self, scene) -> None:
        self.scene = scene
        self.image_data = None
        self.mapper = vtkGPUVolumeRayCastMapper()
        self.mapper.AutoAdjustSampleDistancesOn()
        self.clipping = ClippingManager(self.mapper)
        self.property = vtkVolumeProperty()
        self.property.SetInterpolationTypeToLinear()
        self.property.SetScalarOpacityUnitDistance(1.0)
        self.property.SetAmbient(.15)
        self.property.SetDiffuse(.8)
        self.property.SetSpecular(.25)
        self.property.SetSpecularPower(20)
        self.actor = vtkVolume()
        self.actor.SetMapper(self.mapper)
        self.actor.SetProperty(self.property)
        self.actor.VisibilityOff()
        self.scene.renderer.AddViewProp(self.actor)
        self.render_mode = "composite"
        self._base_distance = self.scene.renderer.GetActiveCamera().GetDistance()
        self._closed = False
        self.set_preset(DEFAULT_VOLUME_PRESET)

    @property
    def settings(self):
        return self.render_mode, self.opacity, *self.color, self.shading

    @property
    def zoom_percent(self):
        return 100 * self._base_distance / self.scene.renderer.GetActiveCamera().GetDistance()

    def set_input(self, image) -> None:
        if (
            not isinstance(image, vtkImageData)
            or any(size <= 0 for size in image.GetDimensions())
            or image.GetPointData().GetScalars() is None
            or image.GetPointData().GetScalars().GetNumberOfComponents() != 1
        ):
            raise ValueError("A nonempty single-component vtkImageData is required")
        self.image_data = image
        self.mapper.SetInputData(image)
        self.clipping.set_input(image)
        self.mapper.SetSampleDistance(min(image.GetSpacing()) / 2)
        self.render_mode = "composite"
        self.set_preset(DEFAULT_VOLUME_PRESET)
        self.actor.VisibilityOn()
        self.reset_camera()

    def set_preset(self, name) -> None:
        if not isinstance(name, str) or name not in VOLUME_PRESETS:
            raise ValueError("Unknown 3D volume preset")
        self.preset_name = name
        self.opacity = 1.0
        self.color = (1.0, 1.0, 1.0)
        self.shading = True
        self._apply_property()

    def set_settings(self, render_mode, opacity, color, shading) -> None:
        if not isinstance(render_mode, str) or render_mode not in VOLUME_RENDER_MODES:
            raise ValueError("Unknown 3D rendering mode")
        opacity = float(opacity)
        color = np.asarray(color, dtype=float)
        if color.shape != (3,) or not np.isfinite(color).all() or not np.isfinite(opacity):
            raise ValueError("Opacity and RGB must be finite")
        if not isinstance(shading, bool):
            raise ValueError("Shading must be a boolean")
        opacity = float(np.clip(opacity, 0, 1))
        color = tuple(float(value) for value in np.clip(color, 0, 1))
        if (render_mode, opacity, *color, shading) == self.settings:
            return
        self.render_mode = render_mode
        self.opacity = opacity
        self.color = color
        self.shading = shading
        self._apply_property()

    def _apply_property(self) -> None:
        colors, alpha = build_transfer_functions(self.preset_name, self.opacity, self.color)
        self.property.SetColor(colors)
        self.property.SetScalarOpacity(alpha)
        self.property.SetShade(self.shading and self.render_mode == "composite")
        if self.render_mode == "composite":
            self.mapper.SetBlendModeToComposite()
        else:
            self.mapper.SetBlendModeToMaximumIntensity()

    def reset_camera(self) -> None:
        if self.image_data is None:
            return
        bounds = np.array(self.image_data.GetBounds()).reshape(3, 2)
        center = bounds.mean(axis=1)
        distance = max(np.linalg.norm(bounds[:, 1] - bounds[:, 0]), 1)
        camera = self.scene.renderer.GetActiveCamera()
        camera.ParallelProjectionOff()
        camera.SetViewAngle(30)
        camera.SetFocalPoint(*center)
        camera.SetPosition(*(center + distance * np.array([1, -1, .75])))
        camera.SetViewUp(0, 0, 1)
        self.scene.renderer.ResetCamera()
        self.scene.renderer.ResetCameraClippingRange()
        self._base_distance = camera.GetDistance()

    def zoom(self, factor) -> None:
        if not np.isfinite(factor) or factor <= 0:
            raise ValueError("Zoom factor must be positive and finite")
        if self.image_data is not None:
            self.scene.renderer.GetActiveCamera().Dolly(factor)
            self.scene.renderer.ResetCameraClippingRange()

    def close(self, **_) -> None:
        if not self._closed:
            self.mapper.ReleaseGraphicsResources(self.scene.render_window)
            self.scene.close()
            self.mapper.RemoveAllInputConnections(0)
            self.actor.SetMapper(None)
            self.mapper = None
            self.clipping.mapper = None
            self.clipping.image = None
            self.image_data = None
            self._closed = True
