"""Slice selection, camera geometry and real offscreen-rendered pixels."""

import unittest

import numpy as np
from vtkmodules.util.numpy_support import vtk_to_numpy
from vtkmodules.vtkCommonDataModel import vtkImageData
from vtkmodules.vtkRenderingCore import vtkWindowToImageFilter

from slice_fixtures import make_slice_image
from medical_viewer.rendering.scene import Scene
from medical_viewer.visualization.slice_viewer import SliceViewer


class SliceViewerTests(unittest.TestCase):
    def setUp(self):
        self.scene = Scene()
        self.addCleanup(self.scene.close)
        self.scene.render_window.SetSize(256, 256)
        self.viewer = SliceViewer(self.scene)

    def test_pipeline_uses_shared_input_and_defaults_to_middle_slice(self):
        image = make_slice_image()
        self.viewer.set_input(image)
        self.assertIs(self.viewer.mapper.GetInput(), image)
        self.assertEqual(self.viewer.slice_index, 1)
        self.assertEqual((self.viewer.slice_min, self.viewer.slice_max), (0, 2))
        self.assertEqual(self.viewer.mapper.GetOrientation(), 2)
        self.assertFalse(self.viewer.mapper.GetSliceAtFocalPoint())
        self.assertFalse(self.viewer.mapper.GetSliceFacesCamera())
        self.assertTrue(self.viewer.actor.GetVisibility())
        self.assertEqual(self.viewer.actor.GetProperty().GetColorWindow(), 400)
        self.assertEqual(self.viewer.actor.GetProperty().GetColorLevel(), 40)
        self.assertEqual(self.scene.renderer.GetViewProps().GetNumberOfItems(), 1)
        self.viewer.set_input(make_slice_image())
        self.assertEqual(self.scene.renderer.GetViewProps().GetNumberOfItems(), 1)

    def test_slice_selection_clamps_at_both_boundaries(self):
        self.viewer.set_input(make_slice_image())
        self.assertEqual(self.viewer.set_slice(-1), 0)
        self.assertEqual(self.viewer.mapper.GetSliceNumber(), 0)
        self.assertEqual(self.viewer.set_slice(3), 2)
        self.assertEqual(self.viewer.mapper.GetSliceNumber(), 2)
        self.assertEqual(self.viewer.set_slice(1), 1)

    def test_oblique_camera_looks_from_inferior_side_with_native_rows_down(self):
        image = make_slice_image(oblique=True)
        self.viewer.set_input(image)
        camera = self.scene.renderer.GetActiveCamera()
        direction = np.array([[image.GetDirectionMatrix().GetElement(r, c) for c in range(3)] for r in range(3)])
        center = [0.0, 0.0, 0.0]
        image.TransformContinuousIndexToPhysicalPoint((23.5, 15.5, 1), center)
        self.assertTrue(camera.GetParallelProjection())
        np.testing.assert_allclose(camera.GetFocalPoint(), center)
        np.testing.assert_allclose(camera.GetViewUp(), -direction[:, 1])
        np.testing.assert_allclose(camera.GetDirectionOfProjection(), direction[:, 2])

    def test_changing_slice_preserves_zoom_and_pan_while_following_plane(self):
        image = make_slice_image(oblique=True)
        self.viewer.set_input(image)
        self.viewer.zoom(1.5)
        camera = self.scene.renderer.GetActiveCamera()
        offset = np.array([2, -3, 1])
        camera.SetPosition(*(np.array(camera.GetPosition()) + offset))
        camera.SetFocalPoint(*(np.array(camera.GetFocalPoint()) + offset))
        old_position = np.array(camera.GetPosition())
        old_focal_point = np.array(camera.GetFocalPoint())
        old_scale = camera.GetParallelScale()
        self.viewer.set_slice(2)
        normal = np.array([image.GetDirectionMatrix().GetElement(r, 2) for r in range(3)])
        np.testing.assert_allclose(camera.GetPosition(), old_position + normal * 2.5)
        np.testing.assert_allclose(camera.GetFocalPoint(), old_focal_point + normal * 2.5)
        self.assertEqual(camera.GetParallelScale(), old_scale)
        self.viewer.reset_camera()
        self.assertAlmostEqual(self.viewer.zoom_percent, 100)
        center = [0.0, 0.0, 0.0]
        image.TransformContinuousIndexToPhysicalPoint((23.5, 15.5, 2), center)
        np.testing.assert_allclose(camera.GetFocalPoint(), center)

    def test_offscreen_pixels_change_with_selected_slice_and_keep_original_hu(self):
        image = make_slice_image()
        original = vtk_to_numpy(image.GetPointData().GetScalars()).copy()
        self.viewer.set_input(image)
        values = []
        for index in range(3):
            self.viewer.set_slice(index)
            self.scene.render()
            capture = vtkWindowToImageFilter()
            capture.SetInput(self.scene.render_window)
            capture.ReadFrontBufferOff()
            capture.SetInputBufferTypeToRGB()
            capture.Update()
            rgb = vtk_to_numpy(capture.GetOutput().GetPointData().GetScalars()).reshape(256, 256, 3)
            values.append(float(rgb[120:136, 120:136].mean()))
            self.assertEqual(self.viewer.mapper.GetSliceNumber(), index)
        np.testing.assert_allclose(values, (0, 127.5, 255), atol=1)
        np.testing.assert_array_equal(vtk_to_numpy(image.GetPointData().GetScalars()), original)

    def test_empty_input_is_hidden_and_invalid_replacement_keeps_old_input(self):
        self.assertFalse(self.viewer.actor.GetVisibility())
        self.assertEqual(self.viewer.set_slice(10), 0)
        image = make_slice_image()
        self.viewer.set_input(image)
        with self.assertRaises(ValueError):
            self.viewer.set_input(vtkImageData())
        self.assertIs(self.viewer.mapper.GetInput(), image)

    def test_reset_fits_current_viewport_and_zoom_rejects_invalid_factor(self):
        self.viewer.set_input(make_slice_image())
        camera = self.scene.renderer.GetActiveCamera()
        scale = camera.GetParallelScale()
        self.scene.render_window.SetSize(128, 512)
        self.viewer.reset_camera()
        self.assertGreater(camera.GetParallelScale(), scale)
        for factor in (0, -1, float("nan"), float("inf")):
            with self.subTest(factor=factor), self.assertRaises(ValueError):
                self.viewer.zoom(factor)
