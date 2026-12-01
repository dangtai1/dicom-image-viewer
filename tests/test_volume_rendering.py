"""Shared HU volume rendering, transfer functions, GPU pixels and native interaction."""

import unittest

import numpy as np
from trame_server.core import Server
from vtkmodules.util.numpy_support import vtk_to_numpy
from vtkmodules.vtkCommonDataModel import vtkImageData
from vtkmodules.vtkRenderingCore import vtkWindowToImageFilter
from vtkmodules.vtkRenderingVolume import vtkVolumeMapper

from medical_viewer.config import AppConfig
from medical_viewer.controllers.volume import VolumeController
from medical_viewer.core.geometry import VolumeGeometry
from medical_viewer.core.volume import Volume
from medical_viewer.rendering.scene import Scene
from medical_viewer.rendering.vtk_image import VtkImage
from medical_viewer.ui.state import initialize_state
from medical_viewer.visualization.volume_renderer import VolumeRenderer


def make_volume_image():
    z, y, x = np.mgrid[-1:1:32j, -1:1:40j, -1:1:48j]
    radius = x*x + y*y + z*z
    data = np.full(radius.shape, -1000, dtype=np.float32)
    data[radius < .7] = 40
    data[(radius > .5) & (radius < .7) & (x < .3)] = 900
    data[((x + .2)**2 + (y - .1)**2 < .025) & (abs(z) < .7)] = 450
    c, s = np.cos(.3), np.sin(.3)
    direction_xyz = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])
    geometry = VolumeGeometry(origin=(12, -23, 34), spacing=(1.2, .9, .7),
                              direction=direction_xyz[:, ::-1])
    return VtkImage(Volume(data, geometry, "volume-test", "lps", ())).image_data


def capture_rgb(renderer):
    renderer.scene.render()
    capture = vtkWindowToImageFilter()
    capture.SetInput(renderer.scene.render_window)
    capture.ReadFrontBufferOff()
    capture.SetInputBufferTypeToRGB()
    capture.Update()
    return vtk_to_numpy(capture.GetOutput().GetPointData().GetScalars()).copy()


class VolumeRenderingTests(unittest.TestCase):
    def setUp(self):
        self.viewer = VolumeRenderer(Scene())
        self.addCleanup(self.viewer.close)
        self.viewer.scene.render_window.SetSize(192, 192)

    def test_pipeline_shares_input_and_geometry_without_mesh_or_hu_changes(self):
        self.assertFalse(self.viewer.actor.GetVisibility())
        image = make_volume_image()
        hu = vtk_to_numpy(image.GetPointData().GetScalars())
        original = hu.copy()
        self.viewer.set_input(image)
        self.assertIs(self.viewer.mapper.GetInput(), image)
        self.assertIs(self.viewer.actor.GetMapper(), self.viewer.mapper)
        self.assertEqual(self.viewer.scene.renderer.GetViewProps().GetNumberOfItems(), 1)
        np.testing.assert_allclose(self.viewer.actor.GetBounds(), image.GetBounds())
        self.assertTrue(self.viewer.actor.GetVisibility())
        self.assertEqual(self.viewer.mapper.GetBlendMode(), vtkVolumeMapper.COMPOSITE_BLEND)
        self.assertEqual(self.viewer.property.GetInterpolationTypeAsString(), "Linear")
        self.assertEqual(self.viewer.property.GetScalarOpacityUnitDistance(), 1)
        camera = self.viewer.scene.renderer.GetActiveCamera()
        center = np.array(image.GetBounds()).reshape(3, 2).mean(axis=1)
        np.testing.assert_allclose(camera.GetFocalPoint(), center)
        self.assertFalse(camera.GetParallelProjection())
        for preset in ("Bone", "Soft Tissue", "CTA"):
            self.viewer.set_preset(preset)
        np.testing.assert_array_equal(hu, original)
        with self.assertRaises(ValueError):
            self.viewer.set_input(vtkImageData())
        self.assertIs(self.viewer.mapper.GetInput(), image)

    def test_preset_transfer_functions_use_original_hu_and_are_distinct(self):
        self.viewer.set_input(make_volume_image())
        for name, hu, color, opacity in (
            ("Bone", 700, (1., .9, .75), .5),
            ("Soft Tissue", 40, (.85, .55, .45), .12),
            ("CTA", 400, (1., .45, .2), .3),
        ):
            with self.subTest(preset=name):
                self.viewer.set_preset(name)
                np.testing.assert_allclose(self.viewer.property.GetRGBTransferFunction().GetColor(hu), color)
                self.assertAlmostEqual(self.viewer.property.GetScalarOpacity().GetValue(hu), opacity)
                self.assertEqual(self.viewer.property.GetScalarOpacity().GetValue(-1000), 0)
        with self.assertRaises(ValueError):
            self.viewer.set_preset("unknown")
        self.assertEqual(self.viewer.preset_name, "CTA")

    def test_color_opacity_and_shading_change_properties_without_resetting_camera(self):
        self.viewer.set_input(make_volume_image())
        self.viewer.zoom(1.3)
        camera = self.viewer.scene.renderer.GetActiveCamera()
        before = (camera.GetPosition(), camera.GetFocalPoint(), camera.GetViewUp())
        self.viewer.set_settings("composite", .4, (.25, .5, 1), False)
        np.testing.assert_allclose(self.viewer.property.GetRGBTransferFunction().GetColor(700), (.25, .45, .75))
        self.assertAlmostEqual(self.viewer.property.GetScalarOpacity().GetValue(700), .2)
        self.assertFalse(self.viewer.property.GetShade())
        self.assertEqual((camera.GetPosition(), camera.GetFocalPoint(), camera.GetViewUp()), before)
        self.viewer.set_settings("mip", .4, (.25, .5, 1), True)
        self.assertEqual(self.viewer.mapper.GetBlendMode(), vtkVolumeMapper.MAXIMUM_INTENSITY_BLEND)
        self.assertFalse(self.viewer.property.GetShade())
        self.assertTrue(self.viewer.shading)
        self.viewer.set_settings("composite", .4, (.25, .5, 1), True)
        self.assertTrue(self.viewer.property.GetShade())
        self.viewer.set_preset("Soft Tissue")
        self.assertEqual((self.viewer.opacity, self.viewer.color, self.viewer.shading), (1., (1., 1., 1.), True))

    def test_invalid_settings_are_atomic_and_finite_values_clamp_to_valid_range(self):
        self.viewer.set_input(make_volume_image())
        self.viewer.set_settings("composite", 2, (-1, 2, .3), False)
        self.assertEqual((self.viewer.opacity, self.viewer.color), (1., (0., 1., .3)))
        for settings in (("bad", .5, (1, 1, 1), True),
                         ("mip", float("nan"), (1, 1, 1), True),
                         ("mip", .5, (1, float("inf"), 1), True),
                         ("mip", .5, (1, 1), True),
                         ("mip", .5, (1, 1, 1), "yes")):
            with self.subTest(settings=settings), self.assertRaises((ValueError, TypeError)):
                self.viewer.set_settings(*settings)
            self.assertEqual((self.viewer.render_mode, self.viewer.opacity, self.viewer.color, self.viewer.shading),
                             ("composite", 1., (0., 1., .3), False))

    def test_gpu_rendered_pixels_respond_to_color_opacity_and_blend_mode(self):
        image = make_volume_image()
        original = vtk_to_numpy(image.GetPointData().GetScalars()).copy()
        self.viewer.set_input(image)
        self.viewer.set_settings("composite", 1, (1, 1, 1), False)
        composite = capture_rgb(self.viewer)
        self.assertGreater(np.count_nonzero(composite.max(axis=1) > 20), 100)
        self.viewer.set_settings("composite", 1, (1, 1, 1), True)
        shaded = capture_rgb(self.viewer)
        self.assertGreater(np.abs(composite.astype(float) - shaded.astype(float)).sum(), 1000)
        self.viewer.set_settings("mip", 1, (1, .05, .05), True)
        mip = capture_rgb(self.viewer)
        self.assertGreater(mip[:, 0].sum(), 4 * mip[:, 1].sum())
        self.assertGreater(np.abs(composite.astype(float) - mip.astype(float)).sum(), 1000)
        for mode in ("composite", "mip"):
            self.viewer.set_settings(mode, 0, (1, 1, 1), False)
            np.testing.assert_allclose(capture_rgb(self.viewer), 0, atol=1)
        np.testing.assert_array_equal(vtk_to_numpy(image.GetPointData().GetScalars()), original)


class VolumeControllerTests(unittest.TestCase):
    def setUp(self):
        self.server = Server(client_type="vue3")
        self.state = self.server.state
        initialize_state(self.state, AppConfig())
        self.viewer = VolumeRenderer(Scene())
        self.addCleanup(self.viewer.close)
        self.viewer.scene.render_window.SetSize(192, 192)
        self.frames = 0
        self.controller = VolumeController(self.state, self.viewer, self.request_frame)
        self.state.ready()

    def request_frame(self):
        self.frames += 1

    def test_state_updates_transfer_functions_and_does_not_change_mpr_settings(self):
        self.controller.set_image(make_volume_image())
        frames = self.frames
        with self.state:
            self.state.volume_opacity = .4
            self.state.volume_red = .25
            self.state.volume_shading = False
            self.state.volume_render_mode = "mip"
        self.assertGreater(self.frames, frames)
        self.assertEqual((self.viewer.render_mode, self.viewer.opacity, self.viewer.color, self.viewer.shading),
                         ("mip", .4, (.25, 1., 1.), False))
        self.assertEqual((self.state.window_width, self.state.window_level, self.state.projection_mode), (400, 40, "slice"))
        frames = self.frames
        self.controller.set_settings("mip", .4, .25, 1, 1, False)
        self.assertEqual(self.frames, frames)
        with self.state:
            self.state.volume_preset = "CTA"
        self.assertEqual((self.viewer.preset_name, self.state.volume_opacity, self.state.volume_red), ("CTA", 1, 1))
        self.assertEqual(self.state.volume_render_mode, "mip")

    def test_native_rotate_pan_zoom_and_reset_preserve_display_settings(self):
        self.controller.set_image(make_volume_image())
        self.viewer.scene.initialize()
        camera = self.viewer.scene.renderer.GetActiveCamera()
        original = (camera.GetPosition(), camera.GetFocalPoint(), camera.GetViewUp())
        old_direction = camera.GetDirectionOfProjection()
        interactor = self.viewer.scene.interactor
        interactor.SetEventInformation(96, 96)
        interactor.LeftButtonPressEvent()
        interactor.SetEventInformation(125, 112)
        interactor.MouseMoveEvent()
        interactor.LeftButtonReleaseEvent()
        self.assertFalse(np.allclose(camera.GetDirectionOfProjection(), old_direction))
        focal = camera.GetFocalPoint()
        interactor.SetEventInformation(96, 96)
        interactor.MiddleButtonPressEvent()
        interactor.SetEventInformation(112, 115)
        interactor.MouseMoveEvent()
        interactor.MiddleButtonReleaseEvent()
        self.assertFalse(np.allclose(camera.GetFocalPoint(), focal))
        distance = camera.GetDistance()
        interactor.MouseWheelForwardEvent()
        self.assertLess(camera.GetDistance(), distance)
        self.assertGreater(self.state.volume_zoom_percent, 100)
        distance = camera.GetDistance()
        interactor.SetEventInformation(96, 96)
        interactor.RightButtonPressEvent()
        interactor.SetEventInformation(96, 120)
        interactor.MouseMoveEvent()
        interactor.RightButtonReleaseEvent()
        self.assertNotAlmostEqual(camera.GetDistance(), distance)
        self.assertAlmostEqual(self.state.volume_zoom_percent, self.viewer.zoom_percent, places=1)
        with self.state:
            self.state.volume_preset = "CTA"
        self.controller.reset_camera()
        np.testing.assert_allclose((camera.GetPosition(), camera.GetFocalPoint(), camera.GetViewUp()), original)
        self.assertEqual(self.state.volume_zoom_percent, 100)
        self.assertEqual(self.state.volume_preset, "CTA")
        self.controller.zoom_in()
        self.assertAlmostEqual(self.state.volume_zoom_percent, 120)
        self.controller.zoom_out()
        self.assertAlmostEqual(self.state.volume_zoom_percent, 100)

    def test_busy_empty_invalid_and_reload_keep_valid_state(self):
        with self.state:
            self.state.volume_preset = "CTA"
            self.state.volume_opacity = .2
        self.controller.zoom_in()
        self.controller.reset_camera()
        self.assertFalse(self.state.volume_ready)
        self.assertEqual((self.state.volume_preset, self.state.volume_opacity), ("Bone", 1))
        self.assertEqual(self.frames, 0)
        self.controller.set_image(make_volume_image())
        with self.state:
            self.state.volume_preset = "CTA"
        self.state.dataset_busy = True
        frames = self.frames
        with self.state:
            self.state.volume_preset = "Soft Tissue"
            self.state.volume_opacity = 0
        self.controller.zoom_in()
        self.assertEqual((self.state.volume_preset, self.state.volume_opacity), ("CTA", 1))
        self.assertEqual(self.frames, frames)
        self.state.dataset_busy = False
        for key, value in (("volume_preset", "bad"), ("volume_render_mode", "bad"),
                           ("volume_opacity", float("nan")), ("volume_blue", None),
                           ("volume_shading", "yes")):
            with self.state:
                self.state[key] = value
            self.assertEqual((self.state.volume_preset, self.state.volume_render_mode, self.state.volume_opacity,
                              self.state.volume_blue, self.state.volume_shading), ("CTA", "composite", 1, 1, True))
        self.controller.zoom_in()
        self.controller.set_image(make_volume_image())
        self.assertEqual((self.state.volume_preset, self.state.volume_zoom_percent), ("Bone", 100))

    def test_left_mouse_tool_can_pan_and_zoom_without_rotating(self):
        self.controller.set_image(make_volume_image())
        self.viewer.scene.initialize()
        camera = self.viewer.scene.renderer.GetActiveCamera()
        interactor = self.viewer.scene.interactor
        direction = camera.GetDirectionOfProjection()
        focal = camera.GetFocalPoint()
        with self.state:
            self.state.volume_mouse_mode = "pan"
        interactor.SetEventInformation(96, 96)
        interactor.LeftButtonPressEvent()
        interactor.SetEventInformation(112, 115)
        interactor.MouseMoveEvent()
        interactor.LeftButtonReleaseEvent()
        self.assertFalse(np.allclose(camera.GetFocalPoint(), focal))
        np.testing.assert_allclose(camera.GetDirectionOfProjection(), direction)
        focal = camera.GetFocalPoint()
        distance = camera.GetDistance()
        with self.state:
            self.state.volume_mouse_mode = "zoom"
        interactor.SetEventInformation(96, 96)
        interactor.LeftButtonPressEvent()
        interactor.SetEventInformation(96, 120)
        interactor.MouseMoveEvent()
        interactor.LeftButtonReleaseEvent()
        self.assertNotAlmostEqual(camera.GetDistance(), distance)
        np.testing.assert_allclose(camera.GetFocalPoint(), focal)
        np.testing.assert_allclose(camera.GetDirectionOfProjection(), direction)
        with self.state:
            self.state.volume_mouse_mode = "unknown"
        self.assertEqual(self.state.volume_mouse_mode, "zoom")
        self.controller.set_image(make_volume_image())
        self.assertEqual(self.state.volume_mouse_mode, "rotate")

    def test_web_keyboard_does_not_exit_vtk_and_r_resets_camera(self):
        self.controller.set_image(make_volume_image())
        self.viewer.scene.initialize()
        interactor = self.viewer.scene.interactor
        exits = []
        interactor.AddObserver("ExitEvent", lambda *_: exits.append(True))
        interactor.SetEventInformation(96, 96)
        for key, symbol in (("e", "Enter"), ("q", "q"), ("e", "e")):
            interactor.SetKeyEventInformation(0, 0, key, 0, symbol)
            interactor.CharEvent()
        self.assertEqual(exits, [])
        self.controller.zoom_in()
        interactor.SetKeyEventInformation(0, 0, "r", 0, "r")
        interactor.CharEvent()
        self.assertEqual(self.state.volume_zoom_percent, 100)
