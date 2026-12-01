"""Native wheel/pan/zoom events and the shared Trame slice-index state."""

import unittest

import numpy as np
from trame_server.core import Server

from medical_viewer.config import AppConfig
from medical_viewer.controllers.slice import SliceController
from medical_viewer.rendering.interaction import configure_slice_interaction
from medical_viewer.rendering.scene import Scene
from medical_viewer.ui.state import initialize_state
from medical_viewer.visualization.slice_viewer import SliceViewer
from slice_fixtures import make_slice_image


class SliceControllerTests(unittest.TestCase):
    def setUp(self):
        self.server = Server(client_type="vue3")
        self.state = self.server.state
        initialize_state(self.state, AppConfig())
        self.scene = Scene()
        self.addCleanup(self.scene.close)
        self.scene.render_window.SetSize(256, 256)
        self.viewer = SliceViewer(self.scene)
        self.frames_requested = 0
        self.controller = SliceController(self.state, self.viewer, self.request_frame)
        configure_slice_interaction(
            self.scene.interactor, self.scene.renderer,
            on_wheel=self.controller.step, on_end=self.controller.sync_camera,
        )
        self.state.ready()

    def request_frame(self):
        self.frames_requested += 1

    def test_loading_sets_slider_range_and_reloading_always_requests_new_frame(self):
        self.controller.set_image(make_slice_image())
        self.assertTrue(self.state.slice_ready)
        self.assertEqual((self.state.slice_min, self.state.slice_max, self.state.slice_index), (0, 2, 1))
        count = self.frames_requested
        self.controller.set_image(make_slice_image())
        self.assertGreater(self.frames_requested, count)
        self.assertEqual(self.state.slice_index, 1)

    def test_slider_state_updates_mapper_and_clamps_invalid_values(self):
        self.controller.set_image(make_slice_image())
        previous_frames = self.frames_requested
        with self.state:
            self.state.slice_index = 2
        self.assertEqual(self.viewer.mapper.GetSliceNumber(), 2)
        self.assertGreater(self.frames_requested, previous_frames)
        previous_frames = self.frames_requested
        self.controller.set_slice(99)
        self.assertEqual((self.state.slice_index, self.viewer.slice_index), (2, 2))
        self.assertEqual(self.frames_requested, previous_frames)
        self.controller.set_slice(-1)
        self.assertEqual((self.state.slice_index, self.viewer.slice_index), (0, 0))
        self.controller.set_slice(float('nan'))
        self.assertEqual(self.state.slice_index, 0)

    def test_native_mouse_wheel_changes_slice_without_zooming(self):
        self.controller.set_image(make_slice_image())
        self.scene.initialize()
        scale = self.scene.renderer.GetActiveCamera().GetParallelScale()
        self.scene.interactor.MouseWheelForwardEvent()
        self.assertEqual((self.state.slice_index, self.viewer.mapper.GetSliceNumber()), (2, 2))
        self.scene.interactor.MouseWheelForwardEvent()
        self.assertEqual(self.state.slice_index, 2)
        self.scene.interactor.MouseWheelBackwardEvent()
        self.assertEqual(self.state.slice_index, 1)
        self.assertEqual(self.scene.renderer.GetActiveCamera().GetParallelScale(), scale)

    def test_native_left_drag_pans_without_rotating_or_changing_window_level(self):
        self.controller.set_image(make_slice_image())
        self.scene.initialize()
        camera = self.scene.renderer.GetActiveCamera()
        old_focal = np.array(camera.GetFocalPoint())
        old_direction = camera.GetDirectionOfProjection()
        interactor = self.scene.interactor
        interactor.SetEventInformation(128, 128)
        interactor.LeftButtonPressEvent()
        interactor.SetEventInformation(152, 145)
        interactor.MouseMoveEvent()
        interactor.LeftButtonReleaseEvent()
        self.assertFalse(np.allclose(camera.GetFocalPoint(), old_focal))
        np.testing.assert_allclose(camera.GetDirectionOfProjection(), old_direction)
        self.assertEqual(self.viewer.actor.GetProperty().GetColorWindow(), 400)
        self.assertEqual(self.viewer.actor.GetProperty().GetColorLevel(), 40)

    def test_zoom_buttons_and_reset_update_camera_and_user_visible_percentage(self):
        self.controller.set_image(make_slice_image())
        scale = self.scene.renderer.GetActiveCamera().GetParallelScale()
        self.controller.zoom_in()
        self.assertLess(self.scene.renderer.GetActiveCamera().GetParallelScale(), scale)
        self.assertAlmostEqual(self.state.slice_zoom_percent, 120)
        self.controller.zoom_out()
        self.assertAlmostEqual(self.scene.renderer.GetActiveCamera().GetParallelScale(), scale)
        self.controller.reset_camera()
        self.assertAlmostEqual(self.state.slice_zoom_percent, 100)

    def test_native_right_drag_zooms_and_updates_percentage(self):
        self.controller.set_image(make_slice_image())
        self.scene.initialize()
        camera = self.scene.renderer.GetActiveCamera()
        scale = camera.GetParallelScale()
        interactor = self.scene.interactor
        interactor.SetEventInformation(128, 128)
        interactor.RightButtonPressEvent()
        interactor.SetEventInformation(128, 160)
        interactor.MouseMoveEvent()
        interactor.RightButtonReleaseEvent()
        self.assertNotAlmostEqual(camera.GetParallelScale(), scale)
        self.assertAlmostEqual(self.state.slice_zoom_percent, self.viewer.zoom_percent, places=1)
        self.assertEqual(self.state.slice_index, 1)

    def test_controls_are_safe_before_loading_and_ignored_during_loading(self):
        self.controller.step(1)
        self.controller.zoom_in()
        self.controller.reset_camera()
        self.assertFalse(self.state.slice_ready)
        self.assertEqual(self.frames_requested, 0)
        self.controller.set_image(make_slice_image())
        self.state.dataset_busy = True
        self.controller.step(1)
        self.assertEqual(self.state.slice_index, 1)
