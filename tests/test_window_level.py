"""Window/level state, native drag interaction and actual rendered pixels."""

import unittest

import numpy as np
from trame_server.core import Server
from vtkmodules.util.numpy_support import vtk_to_numpy
from vtkmodules.vtkRenderingCore import vtkWindowToImageFilter

from medical_viewer.config import AppConfig
from medical_viewer.controllers.slice import SliceController
from medical_viewer.rendering.interaction import configure_slice_interaction
from medical_viewer.rendering.scene import Scene
from medical_viewer.ui.state import initialize_state
from medical_viewer.visualization.slice_viewer import SliceViewer
from slice_fixtures import make_slice_image


class WindowLevelTests(unittest.TestCase):
    def setUp(self):
        self.server = Server(client_type="vue3")
        self.state = self.server.state
        initialize_state(self.state, AppConfig())
        self.scene = Scene()
        self.addCleanup(self.scene.close)
        self.scene.render_window.SetSize(256, 256)
        self.viewer = SliceViewer(self.scene)
        self.frames = 0
        self.controller = SliceController(self.state, self.viewer, self.request_frame)
        self.state.ready()

    def request_frame(self):
        self.frames += 1

    def assert_window(self, width, level, preset):
        self.assertEqual((self.state.window_width, self.state.window_level), (width, level))
        self.assertEqual(self.viewer.actor.GetProperty().GetColorWindow(), width)
        self.assertEqual(self.viewer.actor.GetProperty().GetColorLevel(), level)
        self.assertEqual(self.state.window_level_preset, preset)

    def test_sliders_update_display_preserve_camera_slice_and_skip_duplicate_frames(self):
        self.controller.set_image(make_slice_image())
        self.controller.zoom_in()
        camera = self.scene.renderer.GetActiveCamera()
        before = (camera.GetPosition(), camera.GetFocalPoint(), camera.GetParallelScale())
        frames = self.frames
        with self.state:
            self.state.window_width = 800
            self.state.window_level = -100
        self.assert_window(800, -100, "")
        self.assertEqual(self.frames, frames + 1)
        self.controller.set_slice(2)
        self.assert_window(800, -100, "")
        self.controller.set_slice(1)
        self.assertEqual((camera.GetPosition(), camera.GetFocalPoint(), camera.GetParallelScale()), before)
        frames = self.frames
        self.controller.set_window_level(800, -100)
        self.assertEqual(self.frames, frames)

    def test_presets_reset_and_new_dataset_keep_state_and_actor_consistent(self):
        self.controller.set_image(make_slice_image())
        self.assert_window(400, 40, "Soft Tissue")
        for name, pair in {"Brain": (80, 40), "Bone": (2000, 500),
                           "Soft Tissue": (400, 40), "CTA": (700, 200)}.items():
            with self.subTest(preset=name):
                with self.state:
                    self.state.window_level_preset = name
                self.assert_window(*pair, name)
        with self.state:
            self.state.window_level_preset = "unknown"
        self.assert_window(700, 200, "CTA")
        self.controller.reset_window_level()
        self.assert_window(400, 40, "Soft Tissue")
        self.controller.set_window_level(123, -456)
        self.controller.set_image(make_slice_image())
        self.assert_window(400, 40, "Soft Tissue")

    def test_bounds_and_nonfinite_input_never_invert_or_corrupt_display(self):
        self.controller.set_image(make_slice_image())
        for width, level, expected in [(0, -6000, (1, -5000)), (-9, 6000, (1, 5000)),
                                        (10001, 5, (10000, 5)), (1, -5000, (1, -5000)),
                                        (10000, 5000, (10000, 5000))]:
            with self.state:
                self.state.window_width = width
                self.state.window_level = level
            self.assert_window(*expected, "")
        for bad in (None, "invalid", float("nan"), float("inf"), float("-inf")):
            for width, level in ((bad, 0), (100, bad)):
                with self.subTest(width=width, level=level):
                    with self.state:
                        self.state.window_width = width
                        self.state.window_level = level
                    self.assert_window(10000, 5000, "")

    def test_controls_restore_state_before_data_or_while_loading(self):
        with self.state:
            self.state.window_width = 800
            self.state.window_level_preset = "Bone"
        self.controller.reset_window_level()
        self.assert_window(400, 40, "Soft Tissue")
        self.assertEqual(self.frames, 0)
        self.controller.set_image(make_slice_image())
        self.controller.set_window_level(123, -456)
        self.state.dataset_busy = True
        frames = self.frames
        with self.state:
            self.state.window_width = 1000
            self.state.window_level_preset = "Brain"
        self.controller.reset_window_level()
        self.controller.adjust_window_level(100, 100)
        self.assert_window(123, -456, "")
        self.assertEqual(self.frames, frames)

    def test_native_drag_updates_both_sliders_without_moving_camera_and_resets_with_r(self):
        configure_slice_interaction(
            self.scene.interactor, self.scene.renderer,
            on_wheel=self.controller.step, on_end=self.controller.sync_camera,
            window_level_enabled=lambda: self.state.slice_mouse_mode == "window_level",
            on_window_level=self.controller.adjust_window_level,
            on_reset_window_level=self.controller.reset_window_level,
        )
        self.controller.set_image(make_slice_image())
        self.scene.initialize()
        self.state.slice_mouse_mode = "window_level"
        camera = self.scene.renderer.GetActiveCamera()
        before = (camera.GetPosition(), camera.GetFocalPoint(), camera.GetParallelScale())
        interactor = self.scene.interactor
        interactor.SetEventInformation(128, 128)
        interactor.LeftButtonPressEvent()
        interactor.SetEventInformation(148, 138)
        interactor.MouseMoveEvent()
        self.assert_window(480, 60, "")  # Live sync before release.
        interactor.SetEventInformation(153, 133)
        interactor.MouseMoveEvent()
        interactor.LeftButtonReleaseEvent()
        self.assert_window(500, 50, "")
        self.assertEqual((camera.GetPosition(), camera.GetFocalPoint(), camera.GetParallelScale()), before)
        interactor.SetKeyEventInformation(0, 0, "r", 0, "r")
        interactor.CharEvent()
        self.assert_window(400, 40, "Soft Tissue")

    def test_rendered_brightness_and_contrast_change_without_modifying_hu(self):
        image = make_slice_image()
        hu = vtk_to_numpy(image.GetPointData().GetScalars())
        original = hu.copy()
        self.controller.set_image(image)
        values = []
        for width, level in ((400, 40), (400, 140), (800, 140)):
            self.controller.set_window_level(width, level)
            self.scene.render()
            capture = vtkWindowToImageFilter()
            capture.SetInput(self.scene.render_window)
            capture.ReadFrontBufferOff()
            capture.SetInputBufferTypeToRGB()
            capture.Update()
            rgb = vtk_to_numpy(capture.GetOutput().GetPointData().GetScalars()).reshape(256, 256, 3)
            values.append(float(rgb[120:136, 120:136].mean()))
        np.testing.assert_allclose(values, (127.5, 63.75, 95.625), atol=1)
        self.assertIs(self.viewer.mapper.GetInput(), image)
        np.testing.assert_array_equal(hu, original)

