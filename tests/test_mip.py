"""MIP maxima, millimetre slabs and linked Slice/MIP interaction."""

import unittest

import numpy as np
from trame_server.core import Server
from vtkmodules.util.numpy_support import vtk_to_numpy

from medical_viewer.config import AppConfig
from medical_viewer.controllers.mpr import MprController
from medical_viewer.core.geometry import VolumeGeometry
from medical_viewer.core.volume import Volume
from medical_viewer.rendering.vtk_image import VtkImage
from medical_viewer.ui.state import initialize_state
from medical_viewer.visualization.mip_viewer import MipViewer
from medical_viewer.visualization.mpr_viewer import MprViewer
from test_mpr import make_mpr_image


def make_projection_image():
    # Different maxima at the first, middle and last source planes; all HU negative.
    k, j, i = np.indices((9, 11, 13))
    data = (-950 + 13 * k + 7 * j + 3 * i).astype(np.float32)
    data[0, 2:5, 2:5] = -120
    data[-1, 6:9, 7:10] = -80
    geometry = VolumeGeometry(origin=(12, -23, 34), spacing=(2., 1.5, .8),
                              direction=np.eye(3)[:, ::-1])
    return VtkImage(Volume(data, geometry, "mip", "lps", ())).image_data


def projection_samples(viewer):
    """Return rendered raw HU and the physical location of every output pixel."""
    viewer.scene.render()
    image = viewer.mapper.GetImageReslice().GetOutput()
    hu = vtk_to_numpy(image.GetPointData().GetScalars()).reshape(-1)
    points = []
    for j in range(image.GetDimensions()[1]):
        for i in range(image.GetDimensions()[0]):
            point = [0., 0., 0.]
            image.TransformIndexToPhysicalPoint((i, j, 0), point)
            points.append(point)
    return hu, np.array(points)


class MipProjectionTests(unittest.TestCase):
    def setUp(self):
        self.mpr = MprViewer()
        self.addCleanup(self.mpr.close)
        for viewer in self.mpr.viewers.values():
            viewer.scene.render_window.SetSize(192, 192)
            viewer.mapper.ResampleToScreenPixelsOff()

    def test_full_mip_matches_numpy_max_in_every_direction_including_negative_hu(self):
        image = make_projection_image()
        source = vtk_to_numpy(image.GetPointData().GetScalars()).reshape(9, 11, 13)
        original = source.copy()
        self.mpr.set_input(image)
        self.mpr.set_projection("full_mip", 4)
        for name, viewer in self.mpr.viewers.items():
            with self.subTest(plane=name):
                self.assertIsInstance(viewer, MipViewer)
                self.assertIs(viewer.mapper.GetInput(), image)
                hu, points = projection_samples(viewer)
                expected = source.max(axis=2 - viewer.axis)
                checked = 0
                for value, point in zip(hu, points):
                    ijk = (point - np.array((12, -23, 34))) / (.8, 1.5, 2.)
                    remaining = [axis for axis in range(3) if axis != viewer.axis]
                    if any(ijk[a] < 0 or ijk[a] > (12, 10, 8)[a] for a in remaining):
                        continue
                    indices = [int(round(ijk[a])) for a in remaining[::-1]]
                    # The native grid is preserved with screen resampling disabled.
                    np.testing.assert_allclose(ijk[remaining], np.round(ijk[remaining]), atol=1e-5)
                    self.assertAlmostEqual(value, expected[tuple(indices)], delta=.02)
                    checked += 1
                self.assertGreater(checked, 40)
        np.testing.assert_array_equal(source, original)

    def test_full_mip_is_invariant_to_reference_depth_even_at_volume_ends(self):
        self.mpr.set_input(make_projection_image())
        self.mpr.set_projection("full_mip", 2)
        viewer = self.mpr.viewers["axial"]
        first, points = projection_samples(viewer)
        first = first.copy()
        for position in (34., 50., 37.3):
            self.mpr.set_plane_position("axial", position)
            current, current_points = projection_samples(viewer)
            np.testing.assert_allclose(current_points, points, atol=1e-6)
            np.testing.assert_allclose(current, first, atol=1e-5)
        self.mpr.set_position_lps((14.4, -17., 37.3))
        current, _ = projection_samples(viewer)
        np.testing.assert_allclose(current, first, atol=1e-5)
        self.assertEqual(self.mpr.position_lps[2], 37.3)

    def test_thin_slab_mm_selects_only_the_requested_range_and_follows_crosshair(self):
        image = make_projection_image()
        self.mpr.set_input(image)
        viewer = self.mpr.viewers["axial"]
        for center, thickness in ((42., 4.), (42., 2.), (34., 4.), (50., 4.)):
            self.mpr.set_plane_position("axial", center)
            self.mpr.set_projection("slab_mip", thickness)
            hu, points = projection_samples(viewer)
            checked = 0
            for value, point in zip(hu, points):
                i = round((point[0] - 12) / .8)
                j = round((point[1] + 23) / 1.5)
                if 0 <= i < 13 and 0 <= j < 11:
                    # Piecewise linear HU: evaluate interval endpoints and voxel knots.
                    z0, z1 = max(34, center - thickness/2), min(50, center + thickness/2)
                    z = sorted({z0, z1, *(float(v) for v in np.arange(34, 51, 2) if z0 <= v <= z1)})
                    source = vtk_to_numpy(image.GetPointData().GetScalars()).reshape(9, 11, 13)
                    expected = np.interp(z, np.arange(34, 51, 2), source[:, j, i]).max()
                    self.assertAlmostEqual(value, expected, delta=.02)
                    checked += 1
            self.assertGreater(checked, 40)
            self.assertEqual(viewer.mapper.GetSlabThickness(), thickness)

    def test_oblique_slab_maximum_matches_linear_physical_hu_field_in_all_planes(self):
        self.mpr.set_input(make_mpr_image(True))
        self.mpr.set_projection("slab_mip", 3.7)
        center = self.mpr.position_lps
        for viewer in self.mpr.viewers.values():
            hu, points = projection_samples(viewer)
            checked = 0
            for value, point in zip(hu, points):
                if np.linalg.norm(point - center) > 3:
                    continue
                high = point.copy()
                high[viewer.axis] += 3.7 / 2
                if self.mpr.contains_lps(high):
                    self.assertAlmostEqual(value, np.dot(high, (2, 3, 4)), delta=.001)
                    checked += 1
            self.assertGreater(checked, 5)

    def test_full_oblique_mip_covers_the_whole_ray_and_ignores_outside_background(self):
        image = make_mpr_image(True)
        data = vtk_to_numpy(image.GetPointData().GetScalars())
        data -= 1000  # All-negative HU, including rays outside the reference-plane footprint.
        image.Modified()
        original = data.copy()
        self.mpr.set_input(image)
        self.mpr.set_projection("full_mip", 3.7)
        c, s = np.cos(np.pi/6), np.sin(np.pi/6)
        direction = np.array([[c, 0, -s], [0, 1, 0], [s, 0, c]])
        spacing = np.array([.8, 1.5, 2.])
        projected_outside_reference = 0
        for viewer in self.mpr.viewers.values():
            hu, points = projection_samples(viewer)
            checked = 0
            for value, point in zip(hu, points):
                index = ((point - (12, -23, 34)) @ direction) / spacing
                slope = direction[viewer.axis] / spacing
                low, high = -np.inf, np.inf
                for axis, bound in enumerate((20, 16, 12)):
                    if abs(slope[axis]) < 1e-12:
                        # Mapper grid origins include VTK's ~8e-6 voxel tolerance;
                        # exclude points lying just outside a parallel volume face.
                        if not .0001 < index[axis] < bound - .0001:
                            low, high = 1, 0
                            break
                    else:
                        ends = (np.array([0, bound]) - index[axis]) / slope[axis]
                        low, high = max(low, ends.min()), min(high, ends.max())
                if high - low < 4:  # Avoid sub-sample slivers at the silhouette edge.
                    continue
                end = point.copy()
                end[viewer.axis] += high
                expected = np.dot(end, (2, 3, 4)) - 1000
                # MIP samples at <= half the largest native spacing. The linear
                # field bounds the maximum error from missing the exact exit point.
                self.assertLessEqual(value, expected + .02)
                self.assertGreaterEqual(value, expected - (2, 3, 4)[viewer.axis] * spacing.max()/2 - .02)
                self.assertLess(value, 0)
                projected_outside_reference += not self.mpr.contains_lps(point)
                checked += 1
            self.assertGreater(checked, 20)
        self.assertGreater(projected_outside_reference, 0)
        np.testing.assert_array_equal(data, original)

    def test_mode_switch_restores_slice_and_preserves_camera_wl_and_crosshair(self):
        self.mpr.set_input(make_projection_image())
        viewer = self.mpr.viewers["axial"]
        viewer.zoom(1.3)
        self.mpr.set_window_level(1200, -300)
        camera = viewer.scene.renderer.GetActiveCamera()
        before = (camera.GetPosition(), camera.GetFocalPoint(), camera.GetParallelScale())
        point = self.mpr.position_lps.copy()
        slice_hu, points = projection_samples(viewer)
        slice_hu = slice_hu.copy()
        source = vtk_to_numpy(self.mpr.image_data.GetPointData().GetScalars()).reshape(9, 11, 13)
        for value, sample_point in zip(slice_hu, points):
            i, j = round((sample_point[0] - 12)/.8), round((sample_point[1] + 23)/1.5)
            if 0 <= i < 13 and 0 <= j < 11:
                self.assertAlmostEqual(value, source[4, j, i], delta=.02)
        self.mpr.set_projection("full_mip", 4)
        projected, _ = projection_samples(viewer)
        self.assertGreater(projected.max(), slice_hu.max())
        self.mpr.set_projection("slice", 4)
        restored, _ = projection_samples(viewer)
        np.testing.assert_allclose(restored, slice_hu)
        self.assertEqual((camera.GetPosition(), camera.GetFocalPoint(), camera.GetParallelScale()), before)
        np.testing.assert_allclose(self.mpr.position_lps, point)
        for pane in self.mpr.viewers.values():
            self.assertEqual(pane.window_level, (1200, -300))


class MipControllerTests(unittest.TestCase):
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

    def test_controls_switch_all_planes_and_reuse_preset_crosshair_and_wheel(self):
        self.controller.set_image(make_projection_image())
        frames = self.frames
        with self.state:
            self.state.projection_mode = "slab_mip"
            self.state.slab_thickness_mm = 4.5
        self.assertGreater(self.frames, frames)
        for pane in self.mpr.viewers.values():
            self.assertEqual((pane.projection_mode, pane.slab_thickness_mm), ("slab_mip", 4.5))
        with self.state:
            self.state.window_level_preset = "CTA"
        self.controller.step_plane("coronal", 1)
        for pane in self.mpr.viewers.values():
            self.assertEqual(pane.window_level, (700, 200))
            np.testing.assert_allclose(pane.mapper.GetSlicePlane().GetOrigin(), self.mpr.position_lps)
        frames = self.frames
        self.controller.set_projection("slab_mip", 4.5)
        self.assertEqual(self.frames, frames)

    def test_invalid_busy_empty_and_reload_restore_valid_projection_state(self):
        with self.state:
            self.state.projection_mode = "full_mip"
        self.assertEqual(self.state.projection_mode, "slice")
        self.assertEqual(self.frames, 0)
        self.controller.set_image(make_projection_image())
        self.controller.set_projection("slab_mip", 4)
        for mode, thickness in (("bad", 5), (None, 5), ("slab_mip", None),
                                ("slab_mip", float("nan")), ("full_mip", float("inf"))):
            with self.state:
                self.state.projection_mode = mode
                self.state.slab_thickness_mm = thickness
            self.assertEqual((self.state.projection_mode, self.state.slab_thickness_mm), ("slab_mip", 4))
        self.controller.set_projection("slab_mip", -1)
        self.assertEqual(self.state.slab_thickness_mm, .1)
        self.controller.set_projection("slab_mip", 10000)
        self.assertEqual(self.state.slab_thickness_mm, self.state.slab_max_mm)
        self.state.dataset_busy = True
        with self.state:
            self.state.projection_mode = "full_mip"
            self.state.slab_thickness_mm = 2
        self.assertEqual(self.state.projection_mode, "slab_mip")
        self.assertEqual(self.state.slab_thickness_mm, self.state.slab_max_mm)
        self.state.dataset_busy = False
        self.controller.set_image(make_projection_image())
        self.assertEqual((self.state.projection_mode, self.state.slab_thickness_mm), ("slice", 10))

class FullMipCacheTests(unittest.TestCase):
    def test_crosshair_motion_keeps_full_projection_plane_unmodified(self):
        from medical_viewer.visualization.mpr_viewer import MprViewer
        from test_mpr import make_mpr_image
        mpr=MprViewer()
        self.addCleanup(mpr.close)
        mpr.set_input(make_mpr_image())
        mpr.set_projection('full_mip',10)
        times=[v.mapper.GetSlicePlane().GetMTime() for v in mpr.viewers.values()]
        point=mpr.position_lps.copy();point[2]+=.5
        mpr.set_position_lps(point)
        self.assertEqual(times,[v.mapper.GetSlicePlane().GetMTime() for v in mpr.viewers.values()])
