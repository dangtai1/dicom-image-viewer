"""Anatomical LPS planes, linked crosshairs and real oblique resampling."""

import unittest

import numpy as np
from trame_server.core import Server
from vtkmodules.util.numpy_support import vtk_to_numpy
from vtkmodules.vtkRenderingCore import vtkWindowToImageFilter

from medical_viewer.config import AppConfig
from medical_viewer.core.geometry import VolumeGeometry
from medical_viewer.core.volume import Volume
from medical_viewer.rendering.vtk_image import VtkImage
from medical_viewer.ui.state import initialize_state
from medical_viewer.visualization.slice_viewer import SliceViewer
from medical_viewer.visualization.mpr_viewer import MprViewer
from medical_viewer.controllers.mpr import MprController


def make_mpr_image(oblique=False):
    angle = np.pi / 6 if oblique else 0
    c, s = np.cos(angle), np.sin(angle)
    direction_xyz = np.array([[c, 0, -s], [0, 1, 0], [s, 0, c]])
    geometry = VolumeGeometry(
        origin=(12, -23, 34), spacing=(2.0, 1.5, 0.8),
        direction=direction_xyz[:, ::-1],
    )
    k, j, i = np.indices((13, 17, 21))
    xyz = np.stack((k, j, i), axis=-1) @ geometry.affine[:3, :3].T + geometry.origin
    # Linear physical-coordinate field: interpolation must reproduce it in every plane.
    data = (2 * xyz[..., 0] + 3 * xyz[..., 1] + 4 * xyz[..., 2]).astype(np.float32)
    return VtkImage(Volume(data, geometry, "mpr", "lps", ())).image_data


class MprGeometryTests(unittest.TestCase):
    def setUp(self):
        self.mpr = MprViewer()
        self.addCleanup(self.mpr.close)
        for viewer in self.mpr.viewers.values():
            viewer.scene.render_window.SetSize(256, 256)

    def test_three_slice_viewers_share_input_and_anatomical_camera_directions(self):
        for oblique in (False, True):
            image = make_mpr_image(oblique)
            original = vtk_to_numpy(image.GetPointData().GetScalars()).copy()
            self.mpr.set_input(image)
            expected = {"axial": ((0, 0, 1), (0, -1, 0), (0, 0, 1)),
                        "coronal": ((0, 1, 0), (0, 0, 1), (0, 1, 0)),
                        "sagittal": ((-1, 0, 0), (0, 0, 1), (1, 0, 0))}
            for name, (dop, up, normal) in expected.items():
                with self.subTest(oblique=oblique, plane=name):
                    viewer = self.mpr.viewers[name]
                    self.assertIsInstance(viewer, SliceViewer)
                    self.assertIs(viewer.mapper.GetInput(), image)
                    camera = viewer.scene.renderer.GetActiveCamera()
                    self.assertTrue(camera.GetParallelProjection())
                    np.testing.assert_allclose(camera.GetDirectionOfProjection(), dop, atol=1e-12)
                    np.testing.assert_allclose(camera.GetViewUp(), up, atol=1e-12)
                    np.testing.assert_allclose(viewer.mapper.GetSlicePlane().GetNormal(), normal)
                    np.testing.assert_allclose(viewer.mapper.GetSlicePlane().GetOrigin(), self.mpr.position_lps)
            np.testing.assert_array_equal(vtk_to_numpy(image.GetPointData().GetScalars()), original)

    def test_position_and_crosshair_lines_meet_at_same_physical_point(self):
        image = make_mpr_image(True)
        self.mpr.set_input(image)
        point = [0., 0., 0.]
        image.TransformContinuousIndexToPhysicalPoint((7.25, 6.5, 4.75), point)
        self.mpr.set_position_lps(point)
        np.testing.assert_allclose(self.mpr.position_lps, point)
        for viewer in self.mpr.viewers.values():
            np.testing.assert_allclose(viewer.mapper.GetSlicePlane().GetOrigin(), point)
            for line in viewer.crosshair_lines:
                a, b = np.array(line.GetPoint1()), np.array(line.GetPoint2())
                np.testing.assert_allclose(np.cross(np.array(point) - a, b - a), 0, atol=1e-9)
                self.assertAlmostEqual(viewer.mapper.GetSlicePlane().EvaluateFunction(a), 0)
                self.assertAlmostEqual(viewer.mapper.GetSlicePlane().EvaluateFunction(b), 0)

    def test_plane_motion_clamps_to_actual_oblique_volume_and_keeps_other_lps_axes(self):
        self.mpr.set_input(make_mpr_image(True))
        for name, axis in (("axial", 2), ("coronal", 1), ("sagittal", 0)):
            for direction in (-1, 1):
                before = self.mpr.position_lps.copy()
                self.mpr.set_plane_position(name, direction * 1e6)
                point = self.mpr.position_lps
                np.testing.assert_allclose(np.delete(point, axis), np.delete(before, axis), atol=1e-10)
                index = [0., 0., 0.]
                self.mpr.image_data.TransformPhysicalPointToContinuousIndex(point, index)
                self.assertTrue(np.all(np.array(index) >= -1e-8))
                self.assertTrue(np.all(np.array(index) <= np.array([20, 16, 12]) + 1e-8))
        before = self.mpr.position_lps.copy()
        for invalid in ([float("nan"), 0, 0], [1, 2], None):
            with self.assertRaises((ValueError, TypeError)):
                self.mpr.set_position_lps(invalid)
            np.testing.assert_allclose(self.mpr.position_lps, before)

    def test_oblique_rendered_pixels_match_physical_hu_in_all_three_planes(self):
        image = make_mpr_image(True)
        self.mpr.set_input(image)
        center = self.mpr.position_lps.copy()
        for name, viewer in self.mpr.viewers.items():
            with self.subTest(plane=name):
                viewer.set_window_level(600, 150)
                viewer.scene.render()
                capture = vtkWindowToImageFilter()
                capture.SetInput(viewer.scene.render_window)
                capture.ReadFrontBufferOff()
                capture.SetInputBufferTypeToRGB()
                capture.Update()
                rgb = vtk_to_numpy(capture.GetOutput().GetPointData().GetScalars()).reshape(256, 256, 3)
                # Each other plane contributes a visible, colored crosshair line.
                horizontal = rgb[126:131, 144:152].reshape(-1, 3)
                vertical = rgb[144:152, 126:131].reshape(-1, 3)
                self.assertTrue(np.any(np.ptp(horizontal.astype(float), axis=1) > 100))
                self.assertTrue(np.any(np.ptp(vertical.astype(float), axis=1) > 100))
                right = np.cross(viewer.scene.renderer.GetActiveCamera().GetDirectionOfProjection(),
                                 viewer.scene.renderer.GetActiveCamera().GetViewUp())
                up = np.array(viewer.scene.renderer.GetActiveCamera().GetViewUp())
                mm_per_pixel = 2 * viewer.scene.renderer.GetActiveCamera().GetParallelScale() / 256
                for dx, dy in ((15, 20), (-15, -20)):
                    world = center + right * (dx + .5) * mm_per_pixel + up * (dy + .5) * mm_per_pixel
                    expected_hu = np.dot(world, (2, 3, 4))
                    expected_gray = 255 * ((expected_hu - 150) / 600 + .5)
                    np.testing.assert_allclose(rgb[128 + dy, 128 + dx], expected_gray, atol=3)


class MprControllerTests(unittest.TestCase):
    def test_web_keyboard_never_exits_or_changes_anatomical_orientation(self):
        self.controller.set_image(make_mpr_image())
        point = self.mpr.position_lps.copy()
        for name, viewer in self.mpr.viewers.items():
            with self.subTest(plane=name):
                viewer.scene.initialize()
                interactor = viewer.scene.interactor
                exits = []
                interactor.AddObserver("ExitEvent", lambda *_: exits.append(True))
                camera = viewer.scene.renderer.GetActiveCamera()
                direction = camera.GetDirectionOfProjection()
                for key, symbol in (("e", "Enter"), ("q", "q"), ("e", "e"), ("x", "x")):
                    interactor.SetKeyEventInformation(0, 0, key, 0, symbol)
                    interactor.CharEvent()
                self.assertEqual(exits, [])
                np.testing.assert_allclose(camera.GetDirectionOfProjection(), direction)
                np.testing.assert_allclose(self.mpr.position_lps, point)
                self.controller.set_window_level(800, 200)
                interactor.SetKeyEventInformation(0, 0, "r", 0, "r")
                interactor.CharEvent()
                self.assertEqual(viewer.window_level, (400, 40))

    def setUp(self):
        self.server = Server(client_type="vue3")
        self.state = self.server.state
        initialize_state(self.state, AppConfig())
        self.mpr = MprViewer()
        self.addCleanup(self.mpr.close)
        self.frames = 0
        self.controller = MprController(self.state, self.mpr, self.request_frame)
        self.state.ready()

    def request_frame(self):
        self.frames += 1

    def test_sliders_link_lps_crosshair_and_window_level_in_all_views(self):
        self.controller.set_image(make_mpr_image(True))
        point = self.mpr.position_lps.copy()
        frames = self.frames
        with self.state:
            self.state.coronal_position = point[1] + 1.5
        self.assertGreater(self.frames, frames)
        frames = self.frames
        self.controller.set_plane_position("coronal", point[1] + 1.5)
        self.assertEqual(self.frames, frames)
        point[1] += 1.5
        np.testing.assert_allclose(self.state.mpr_position_lps, point)
        for viewer in self.mpr.viewers.values():
            np.testing.assert_allclose(viewer.mapper.GetSlicePlane().GetOrigin(), point)
        with self.state:
            self.state.window_level_preset = "Bone"
        for viewer in self.mpr.viewers.values():
            self.assertEqual(viewer.window_level, (2000, 500))
        self.controller.adjust_window_level(-100, -20)
        for viewer in self.mpr.viewers.values():
            self.assertEqual(viewer.window_level, (1900, 480))
        self.assertEqual(self.state.window_level_preset, "")
        before = self.mpr.position_lps.copy()
        self.controller.reset_window_level()
        np.testing.assert_allclose(self.mpr.position_lps, before)
        for viewer in self.mpr.viewers.values():
            self.assertEqual(viewer.window_level, (400, 40))

    def test_wheel_pan_zoom_and_reset_are_independent_per_view(self):
        self.controller.set_image(make_mpr_image())
        for name, viewer in self.mpr.viewers.items():
            viewer.scene.render_window.SetSize(256, 256)
            viewer.reset_camera()
            viewer.scene.initialize()
        before = self.mpr.position_lps.copy()
        coronal = self.mpr.viewers["coronal"]
        coronal.scene.interactor.MouseWheelForwardEvent()
        self.assertAlmostEqual(self.mpr.position_lps[1] - before[1], 1.5)
        np.testing.assert_allclose(self.mpr.position_lps[[0, 2]], before[[0, 2]])
        scale = self.mpr.viewers["axial"].scene.renderer.GetActiveCamera().GetParallelScale()
        self.controller.zoom_plane("coronal", 1.2)
        self.assertAlmostEqual(self.state.coronal_zoom_percent, 120)
        self.assertEqual(self.mpr.viewers["axial"].scene.renderer.GetActiveCamera().GetParallelScale(), scale)
        camera = coronal.scene.renderer.GetActiveCamera()
        focal = camera.GetFocalPoint()
        interactor = coronal.scene.interactor
        interactor.SetEventInformation(128, 128)
        interactor.MiddleButtonPressEvent()
        interactor.SetEventInformation(145, 145)
        interactor.MouseMoveEvent()
        interactor.MiddleButtonReleaseEvent()
        self.assertFalse(np.allclose(camera.GetFocalPoint(), focal))
        position = self.mpr.position_lps.copy()
        self.controller.zoom_plane("axial", 1.4)
        axial_scale = self.mpr.viewers["axial"].scene.renderer.GetActiveCamera().GetParallelScale()
        self.controller.reset_plane_camera("coronal")
        self.assertEqual(self.mpr.viewers["axial"].scene.renderer.GetActiveCamera().GetParallelScale(), axial_scale)
        self.assertAlmostEqual(self.state.coronal_zoom_percent, 100)
        np.testing.assert_allclose(self.mpr.position_lps, position)
        interactor.SetEventInformation(128, 128)
        interactor.RightButtonPressEvent()
        interactor.SetEventInformation(128, 155)
        interactor.MouseMoveEvent()
        interactor.RightButtonReleaseEvent()
        self.assertNotEqual(self.state.coronal_zoom_percent, 100)
        np.testing.assert_allclose(self.mpr.position_lps, position)

    def test_crosshair_mouse_pick_uses_lps_and_wl_drag_syncs_live(self):
        self.controller.set_image(make_mpr_image(True))
        viewer = self.mpr.viewers["sagittal"]
        viewer.scene.render_window.SetSize(256, 256)
        viewer.reset_camera()
        viewer.scene.initialize()
        point = self.mpr.position_lps.copy()
        self.state.slice_mouse_mode = "crosshair"
        interactor = viewer.scene.interactor
        interactor.SetEventInformation(145, 140)
        interactor.LeftButtonPressEvent()
        interactor.LeftButtonReleaseEvent()

        picked = viewer.display_to_lps(145, 140)
        mm_per_pixel = 2 * viewer.scene.renderer.GetActiveCamera().GetParallelScale() / 256
        # Sagittal display: right = +P, up = +S. This expectation is independent
        # of display_to_lps, so swapping screen x/y must be detected.
        expected = point + np.array([0, 17, 12]) * mm_per_pixel
        np.testing.assert_allclose(picked, expected, atol=1e-8)
        np.testing.assert_allclose(self.mpr.position_lps, picked, atol=1e-8)
        self.assertAlmostEqual(self.mpr.position_lps[0], point[0])
        self.state.slice_mouse_mode = "window_level"
        interactor.SetEventInformation(128, 128)
        interactor.LeftButtonPressEvent()
        interactor.SetEventInformation(138, 138)
        interactor.MouseMoveEvent()
        for pane in self.mpr.viewers.values():
            self.assertEqual(pane.window_level, (440, 60))
        interactor.LeftButtonReleaseEvent()

    def test_outside_image_pick_is_ignored_and_crosshair_follows_pan_zoom(self):
        self.controller.set_image(make_mpr_image(True))
        viewer = self.mpr.viewers["axial"]
        viewer.scene.render_window.SetSize(256, 256)
        viewer.reset_camera()
        camera = viewer.scene.renderer.GetActiveCamera()
        offset = np.array([1.5, -2.5, 0.])
        camera.SetPosition(*(np.array(camera.GetPosition()) + offset))
        camera.SetFocalPoint(*(np.array(camera.GetFocalPoint()) + offset))
        viewer.zoom(1.3)
        before = self.mpr.position_lps.copy()
        self.controller.pick_position("axial", -10000, -10000)
        np.testing.assert_allclose(self.mpr.position_lps, before)
        picked = viewer.display_to_lps(128, 128)
        np.testing.assert_allclose(picked, before + offset, atol=1e-8)
        self.controller.pick_position("axial", 128, 128)
        np.testing.assert_allclose(self.state.mpr_position_lps, picked, atol=1e-8)
        np.testing.assert_allclose(camera.GetFocalPoint(), before + offset, atol=1e-8)

    def test_no_data_busy_invalid_and_reload_are_safe(self):
        self.controller.step_plane("axial", 1)
        self.controller.reset_plane_camera("coronal")
        self.assertEqual(self.frames, 0)
        self.controller.set_image(make_mpr_image(True))
        before = self.mpr.position_lps.copy()
        self.state.dataset_busy = True
        self.controller.step_plane("sagittal", 1)
        self.controller.set_position_lps([0, 0, 0])
        np.testing.assert_allclose(self.mpr.position_lps, before)
        self.state.dataset_busy = False
        with self.state:
            self.state.axial_position = float("nan")
        self.assertAlmostEqual(self.state.axial_position, before[2])
        self.controller.set_image(make_mpr_image())
        np.testing.assert_allclose(self.mpr.position_lps, (20, -11, 46))
        for viewer in self.mpr.viewers.values():
            self.assertEqual(viewer.window_level, (400, 40))
            self.assertAlmostEqual(viewer.zoom_percent, 100)
