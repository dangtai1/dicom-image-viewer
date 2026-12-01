"""M11 lasso projection, binary GPU masks, bounded history and source ownership."""

import gc
import threading
import unittest
import weakref
import zlib

import numpy as np
from vtkmodules.util.numpy_support import vtk_to_numpy

from medical_viewer.core.volume_mask import LassoProjection, prepare_lasso_edit, ClipCancelled
from medical_viewer.rendering.clipping import FreeformClipping, snapshot_projection
from medical_viewer.rendering.scene import Scene
from medical_viewer.visualization.volume_renderer import VolumeRenderer
from test_volume_rendering import make_volume_image, capture_rgb


FULL = [[0, 0], [1, 0], [1, 1], [0, 1]]
LEFT = [[0, 0], [.5, 0], [.5, 1], [0, 1]]


def unpack(edit, shape):
    return np.unpackbits(np.frombuffer(zlib.decompress(edit.data), dtype=np.uint8),
                         count=int(np.prod(shape)), bitorder="little").reshape(shape).astype(bool)


def grid_projection(viewport=(100, 80)):
    # IJK centres project to ((x+.5)/7, (y+.5)/5), including a nonzero extent.
    matrix = np.array([[2/7, 0, 0, -1+1/7-4/7],
                       [0, -2/5, 0, 1-1/5-2/5],
                       [0, 0, 0, .5], [0, 0, 0, 1.]])
    return LassoProjection((3, 5, 7), (2, -1, 4), matrix, viewport)


def scalar_inside(point, polygon):
    # Independent winding-number oracle; edges belong to the selected region.
    x, y = point
    winding = 0
    for a, b in zip(polygon, polygon[1:] + polygon[:1]):
        cross = (b[0]-a[0])*(y-a[1]) - (b[1]-a[1])*(x-a[0])
        if abs(cross) < 1e-10 and min(a[0], b[0])-1e-10 <= x <= max(a[0], b[0])+1e-10 and min(a[1], b[1])-1e-10 <= y <= max(a[1], b[1])+1e-10:
            return True
        if a[1] <= y < b[1] and cross > 0:
            winding += 1
        elif b[1] <= y < a[1] and cross < 0:
            winding -= 1
    return winding != 0


class LassoGeometryTests(unittest.TestCase):
    def test_self_intersections_use_even_odd_fill_and_duplicate_closure_is_allowed(self):
        projection = grid_projection()
        bowtie = [[0, 0], [1, 1], [0, 1], [1, 0]]
        edit = prepare_lasso_edit(projection, bowtie + [bowtie[0]], 'remove_inside')
        self.assertGreater(edit.removed_voxels, 0)
        self.assertLess(edit.removed_voxels, 105)
        self.assertEqual(prepare_lasso_edit(projection, FULL+FULL, 'remove_inside').removed_voxels, 0)

    def test_concave_polygon_and_boundary_centres_match_independent_oracle(self):
        projection = grid_projection()
        polygon = [[.1, .1], [.8, .1], [.8, .5], [.5, .5], [.5, .9], [.1, .9]]
        expected = np.array([[scalar_inside(((x+.5)/7, (y+.5)/5), polygon)
                              for x in range(7)] for y in range(5)])
        for mode in ("remove_inside", "remove_outside"):
            edit = prepare_lasso_edit(projection, polygon, mode)
            selected = expected if mode == "remove_inside" else ~expected
            np.testing.assert_array_equal(unpack(edit, projection.shape), np.broadcast_to(selected, projection.shape))
            self.assertEqual(edit.removed_voxels, int(selected.sum()) * 3)

    def test_pixel_density_does_not_change_geometry_or_non_byte_aligned_slices(self):
        polygon = [[.15, .13], [.81, .25], [.61, .85], [.19, .71]]
        reference = unpack(prepare_lasso_edit(grid_projection(), polygon, "remove_inside"), (3, 5, 7))
        for size in ((200, 160), (1000, 800), (11, 9)):
            np.testing.assert_array_equal(unpack(prepare_lasso_edit(grid_projection(size), polygon, "remove_inside"), (3, 5, 7)), reference)

    def test_existing_hidden_voxels_are_not_added_to_a_new_undo_delta(self):
        projection = grid_projection()
        visible = np.full(projection.shape, 255, dtype=np.uint8)
        visible[:, :, :3] = 0
        edit = prepare_lasso_edit(projection, FULL, "remove_inside", visible=visible)
        np.testing.assert_array_equal(unpack(edit, projection.shape), visible != 0)
        self.assertEqual(edit.removed_voxels, 3 * 5 * 4)

    def test_behind_camera_and_outside_depth_are_excluded_from_inside_selection(self):
        base = grid_projection()
        for matrix in (base.index_to_clip * np.array([[1], [1], [1], [-1]]),
                       base.index_to_clip + np.array([[0, 0, 0, 0], [0, 0, 0, 0], [0, 0, 0, 2], [0, 0, 0, 0]])):
            projection = LassoProjection(base.shape, base.extent_min, matrix, base.viewport)
            self.assertEqual(prepare_lasso_edit(projection, FULL, "remove_inside").removed_voxels, 0)
            self.assertEqual(prepare_lasso_edit(projection, FULL, "remove_outside").removed_voxels, 105)

    def test_invalid_lassos_and_cancel_are_rejected(self):
        projection = grid_projection()
        for polygon in ([], [[0, 0], [1, 1]], [[.1, .1], [.2, .2], [.3, .3]],
                        [[0, 0], [1, 0], [float('nan'), 1]], [[0, 0], [2, 0], [1, 1]], [[0, 0]] * 2049):
            with self.subTest(polygon=str(polygon)[:60]), self.assertRaises(ValueError):
                prepare_lasso_edit(projection, polygon, "remove_inside")
        with self.assertRaises(ValueError):
            prepare_lasso_edit(projection, FULL, "invalid")
        cancel = threading.Event()
        cancel.set()
        with self.assertRaises(ClipCancelled):
            prepare_lasso_edit(projection, FULL, "remove_inside", cancel=cancel)


class FreeformClippingTests(unittest.TestCase):
    def setUp(self):
        self.viewer = VolumeRenderer(Scene())
        self.addCleanup(self.viewer.close)
        self.viewer.scene.render_window.SetSize(192, 192)
        self.image = make_volume_image()
        self.viewer.set_input(self.image)
        self.clip = self.viewer.clipping

    def cut(self, polygon=LEFT, mode="remove_inside"):
        projection = snapshot_projection(self.image, self.viewer.scene.renderer, self.viewer.actor, (192, 192))
        edit = prepare_lasso_edit(projection, polygon, mode, visible=self.clip.mask)
        return self.clip.apply(edit)

    def test_perspective_parallel_and_oblique_geometry_match_vtk_world_to_display(self):
        camera = self.viewer.scene.renderer.GetActiveCamera()
        polygon = [[.2, .1], [.85, .3], [.6, .6], [.75, .88], [.15, .8]]
        for parallel in (False, True):
            camera.SetParallelProjection(parallel)
            camera.Azimuth(31)
            camera.Elevation(13)
            self.viewer.scene.renderer.ResetCameraClippingRange()
            projection = snapshot_projection(self.image, self.viewer.scene.renderer, self.viewer.actor, (192, 192))
            actual = unpack(prepare_lasso_edit(projection, polygon, "remove_inside"), projection.shape)
            # Compare a sampled lattice against VTK's own homogeneous world projection.
            for z in range(0, 32, 5):
                for y in range(0, 40, 7):
                    for x in range(0, 48, 7):
                        world = [0., 0., 0.]
                        self.image.TransformIndexToPhysicalPoint((x, y, z), world)
                        renderer = self.viewer.scene.renderer
                        renderer.SetWorldPoint(*world, 1)
                        renderer.WorldToDisplay()
                        px, py, depth = renderer.GetDisplayPoint()
                        expected = 0 <= depth <= 1 and scalar_inside((px/192, 1-py/192), polygon)
                        self.assertEqual(bool(actual[z, y, x]), expected, (parallel, x, y, z))

    def test_multiple_angles_undo_redo_branch_and_reset_preserve_source_camera_and_tf(self):
        hu = vtk_to_numpy(self.image.GetPointData().GetScalars()).copy()
        camera = self.viewer.scene.renderer.GetActiveCamera()
        color, alpha = self.viewer.property.GetRGBTransferFunction(), self.viewer.property.GetScalarOpacity()
        before = camera.GetPosition(), camera.GetFocalPoint(), camera.GetViewUp()
        self.assertTrue(self.cut())
        first = self.clip.mask.copy()
        self.assertTrue(self.clip.can_undo)
        camera.Azimuth(75)
        self.viewer.scene.renderer.ResetCameraClippingRange()
        rotated = camera.GetPosition(), camera.GetFocalPoint(), camera.GetViewUp()
        self.assertTrue(self.cut())
        second = self.clip.mask.copy()
        self.assertLess(np.count_nonzero(second), np.count_nonzero(first))
        self.assertTrue(self.clip.undo())
        np.testing.assert_array_equal(self.clip.mask, first)
        self.assertTrue(self.clip.redo())
        np.testing.assert_array_equal(self.clip.mask, second)
        self.clip.undo()
        self.assertTrue(self.cut([[.5, 0], [1, 0], [1, 1], [.5, 1]]))
        self.assertFalse(self.clip.can_redo)
        self.clip.reset()
        self.assertIsNone(self.clip.mask)
        self.assertIsNone(self.viewer.mapper.GetMaskInput())
        self.assertFalse(self.clip.can_undo)
        self.assertFalse(self.clip.can_redo)
        self.assertEqual(self.clip.history_bytes, 0)
        self.assertIs(color, self.viewer.property.GetRGBTransferFunction())
        self.assertIs(alpha, self.viewer.property.GetScalarOpacity())
        self.assertEqual(rotated, (camera.GetPosition(), camera.GetFocalPoint(), camera.GetViewUp()))
        self.assertNotEqual(before, rotated)
        np.testing.assert_array_equal(vtk_to_numpy(self.image.GetPointData().GetScalars()), hu)
        self.assertIs(self.viewer.mapper.GetInput(), self.image)
        self.assertEqual(self.viewer.mapper.GetNumberOfClippingPlanes(), 0)

    def test_binary_mask_renders_composite_and_mip_and_reset_restores_pixels(self):
        for mode in ("composite", "mip"):
            self.viewer.set_settings(mode, 1, (1, 1, 1), False)
            self.clip.reset()
            full = capture_rgb(self.viewer)
            self.assertTrue(self.cut(FULL))
            self.assertEqual(self.clip.mask.dtype, np.uint8)
            self.assertEqual(self.clip.mask.shape, (32, 40, 48))
            np.testing.assert_allclose(capture_rgb(self.viewer), 0, atol=1)
            self.clip.undo()
            np.testing.assert_allclose(capture_rgb(self.viewer), full, atol=1)
            self.clip.redo()
            np.testing.assert_allclose(capture_rgb(self.viewer), 0, atol=1)
            self.clip.reset()
            self.assertTrue(self.cut(LEFT, "remove_outside"))
            partial = capture_rgb(self.viewer)
            self.assertGreater(partial.sum(), 100)
            self.assertLess(partial.sum(), full.sum() * .9)
            self.clip.reset()
            np.testing.assert_allclose(capture_rgb(self.viewer), full, atol=1)

    def test_history_is_bounded_noops_keep_redo_and_reload_releases_masks(self):
        self.viewer.clipping = self.clip = FreeformClipping(self.viewer.mapper, self.viewer.scene.render_window,
                                                           max_steps=2, max_history_bytes=1024*1024)
        self.clip.set_input(self.image)
        self.cut([[0, 0], [.25, 0], [.25, 1], [0, 1]])
        self.cut([[.25, 0], [.5, 0], [.5, 1], [.25, 1]])
        self.cut([[.5, 0], [.75, 0], [.75, 1], [.5, 1]])
        self.assertTrue(self.clip.history_limited)
        self.assertLessEqual(self.clip.history_bytes, 1024*1024)
        self.clip.undo()
        self.clip.undo()
        self.assertFalse(self.clip.can_undo)
        self.assertGreater(self.clip.removed_voxels, 0, 'Pruning history must retain older cuts')
        self.assertFalse(self.cut([[0, 0], [.25, 0], [.25, 1], [0, 1]]))
        self.assertTrue(self.clip.can_redo)
        mask = weakref.ref(self.clip.mask)
        self.viewer.set_input(make_volume_image())
        gc.collect()
        self.assertIsNone(mask())
        self.assertIsNone(self.clip.mask)
        self.assertEqual(self.clip.history_bytes, 0)

    def test_mask_has_same_geometry_is_shared_with_vtk_and_close_releases_buffer(self):
        self.cut()
        mask_image = self.viewer.mapper.GetMaskInput()
        self.assertEqual(mask_image.GetExtent(), self.image.GetExtent())
        self.assertEqual(mask_image.GetOrigin(), self.image.GetOrigin())
        self.assertEqual(mask_image.GetSpacing(), self.image.GetSpacing())
        self.assertEqual(tuple(mask_image.GetDirectionMatrix().GetElement(i, j) for i in range(3) for j in range(3)),
                         tuple(self.image.GetDirectionMatrix().GetElement(i, j) for i in range(3) for j in range(3)))
        self.assertTrue(np.shares_memory(vtk_to_numpy(mask_image.GetPointData().GetScalars()), self.clip.mask))
        mask = weakref.ref(self.clip.mask)
        del mask_image
        self.viewer.close()
        gc.collect()
        self.assertIsNone(mask())

    def test_reset_releases_mask_retained_by_the_gpu_mapper_cache(self):
        original = capture_rgb(self.viewer)
        camera = self.viewer.scene.renderer.GetActiveCamera()
        position = camera.GetPosition()
        color = self.viewer.property.GetRGBTransferFunction()
        self.cut()
        capture_rgb(self.viewer)
        mask = weakref.ref(self.clip.mask)
        self.clip.reset()
        gc.collect()
        self.assertIsNone(mask(), 'VTK texture cache retains the old mask buffer')
        self.assertEqual(camera.GetPosition(), position)
        self.assertIs(self.viewer.property.GetRGBTransferFunction(), color)
        np.testing.assert_allclose(capture_rgb(self.viewer), original, atol=1)

    def test_history_byte_budget_and_failed_commit_are_atomic(self):
        from unittest.mock import patch
        self.cut([[0, 0], [.4, 0], [.4, 1], [0, 1]])
        first = self.clip.mask.copy()
        first_bytes = self.clip.history_bytes
        projection = snapshot_projection(self.image, self.viewer.scene.renderer, self.viewer.actor, (192, 192))
        edit = prepare_lasso_edit(projection, FULL, 'remove_inside', visible=self.clip.mask)
        with patch('medical_viewer.rendering.clipping.np.empty', side_effect=MemoryError):
            with self.assertRaises(MemoryError):
                self.clip.apply(edit)
        np.testing.assert_array_equal(self.clip.mask, first)
        self.assertEqual(self.clip.history_bytes, first_bytes)
        self.clip.max_history_bytes = 1
        with self.assertRaises(ValueError):
            self.clip.apply(edit)
        np.testing.assert_array_equal(self.clip.mask, first)
        self.clip.max_history_bytes = max(first_bytes, len(edit.data))
        self.clip.apply(edit)
        self.assertLessEqual(self.clip.history_bytes, self.clip.max_history_bytes)
        self.assertTrue(self.clip.history_limited)
        self.clip.undo()
        np.testing.assert_array_equal(self.clip.mask, first)
        self.assertFalse(self.clip.can_undo)
