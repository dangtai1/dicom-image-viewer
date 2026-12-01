"""HU values, LPS geometry and shared memory at the NumPy/VTK boundary."""

from dataclasses import replace
import gc
import itertools
import unittest
import weakref

import numpy as np
from vtkmodules.util.numpy_support import vtk_to_numpy
from vtkmodules.vtkCommonCore import VTK_FLOAT
from vtkmodules.vtkImagingCore import vtkImageCast

from medical_viewer.core.geometry import VolumeGeometry
from medical_viewer.core.volume import Volume
from medical_viewer.rendering.vtk_image import VtkConversionError, VtkImage


def make_volume(*, oblique=False):
    data = np.arange(24, dtype=np.float32).reshape(2, 3, 4) * 0.25 - 1024
    c = np.sqrt(0.5)
    if oblique:
        x, y, z = [c, c, 0], [0, 0, 1], [c, -c, 0]
    else:
        x, y, z = [1, 0, 0], [0, 1, 0], [0, 0, 1]
    geometry = VolumeGeometry(
        origin=(12.5, -30.25, 100), spacing=(2.5, 0.8, 0.45),
        direction=np.column_stack((z, y, x)),
    )
    return Volume(data, geometry, "synthetic-series", "synthetic-frame", ())


class VtkImageTests(unittest.TestCase):
    def test_dimensions_spacing_origin_direction_and_scalar_type(self):
        volume = make_volume(oblique=True)
        image = VtkImage(volume).image_data
        self.assertEqual(image.GetDimensions(), (4, 3, 2))
        self.assertEqual(image.GetExtent(), (0, 3, 0, 2, 0, 1))
        self.assertEqual(image.GetSpacing(), (0.45, 0.8, 2.5))
        self.assertEqual(image.GetOrigin(), (12.5, -30.25, 100))
        direction = [[image.GetDirectionMatrix().GetElement(r, c) for c in range(3)] for r in range(3)]
        np.testing.assert_allclose(direction, volume.geometry.direction[:, ::-1])
        scalars = image.GetPointData().GetScalars()
        self.assertEqual(scalars.GetDataType(), VTK_FLOAT)
        self.assertEqual(scalars.GetNumberOfComponents(), 1)
        self.assertEqual(scalars.GetNumberOfTuples(), 24)
        self.assertEqual(scalars.GetName(), "HU")

    def test_every_voxel_keeps_hu_and_array_order(self):
        volume = make_volume()
        image = VtkImage(volume).image_data
        for k, j, i in np.ndindex(volume.data.shape):
            self.assertEqual(image.GetScalarComponentAsFloat(i, j, k, 0), float(volume.data[k, j, i]))
        round_trip = vtk_to_numpy(image.GetPointData().GetScalars()).reshape(volume.data.shape)
        np.testing.assert_array_equal(round_trip, volume.data)
        self.assertEqual(image.GetScalarRange(), (-1024, -1018.25))

    def test_axial_and_oblique_physical_points_inverse_and_bounds(self):
        for oblique in (False, True):
            with self.subTest(oblique=oblique):
                volume = make_volume(oblique=oblique)
                image = VtkImage(volume).image_data
                # Compare all points with the established core geometry contract.
                for k, j, i in np.ndindex(volume.data.shape):
                    expected = volume.geometry.voxel_to_patient((k, j, i))
                    np.testing.assert_allclose(image.GetPoint(image.ComputePointId((i, j, k))), expected)
                # An independent analytic corner catches row/column/normal swaps.
                if oblique:
                    c = np.sqrt(0.5)
                    expected = np.array(volume.geometry.origin) + np.array([c, c, 0]) * 1.35 + np.array([0, 0, 1]) * 1.6 + np.array([c, -c, 0]) * 2.5
                else:
                    expected = np.array(volume.geometry.origin) + [1.35, 1.6, 2.5]
                point = [0.0, 0.0, 0.0]
                image.TransformContinuousIndexToPhysicalPoint((3, 2, 1), point)
                np.testing.assert_allclose(point, expected)
                index = [0.0, 0.0, 0.0]
                image.TransformPhysicalPointToContinuousIndex(point, index)
                np.testing.assert_allclose(index, (3, 2, 1))
                image.TransformContinuousIndexToPhysicalPoint((1.5, 0.25, 0.5), point)
                np.testing.assert_allclose(point, volume.geometry.voxel_to_patient((0.5, 0.25, 1.5)))
                corners = np.array([
                    volume.geometry.voxel_to_patient((k, j, i))
                    for k, j, i in itertools.product((0, 1), (0, 2), (0, 3))
                ])
                bounds = np.column_stack((corners.min(axis=0), corners.max(axis=0))).ravel()
                np.testing.assert_allclose(image.GetBounds(), bounds)

    def test_scalars_share_numpy_memory_in_both_directions(self):
        volume = make_volume()
        image = VtkImage(volume).image_data
        view = vtk_to_numpy(image.GetPointData().GetScalars())
        self.assertTrue(np.shares_memory(view, volume.data))
        self.assertEqual(view.ctypes.data, volume.data.ctypes.data)
        volume.data[1, 2, 3] = -12.5
        self.assertEqual(image.GetScalarComponentAsFloat(3, 2, 1, 0), -12.5)
        image.SetScalarComponentFromFloat(0, 0, 0, 0, -100.25)
        self.assertEqual(volume.data[0, 0, 0], -100.25)

    def test_two_pipelines_consume_the_same_image_and_scalar_buffer(self):
        shared = VtkImage(make_volume())
        first, second = vtkImageCast(), vtkImageCast()
        first.SetInputData(shared.image_data)
        second.SetInputData(shared.image_data)
        self.assertIs(first.GetInput(), second.GetInput())
        self.assertIs(first.GetInput(), shared.image_data)
        first.SetOutputScalarTypeToFloat()
        first.Update()
        np.testing.assert_array_equal(
            vtk_to_numpy(first.GetOutput().GetPointData().GetScalars()), shared.volume.data.reshape(-1),
        )

    def test_image_keeps_source_buffer_alive_after_local_owners_are_released(self):
        volume = make_volume()
        source_ref = weakref.ref(volume.data)
        owner = VtkImage(volume)
        image = owner.image_data
        del volume, owner
        gc.collect()
        self.assertIsNotNone(source_ref())
        self.assertEqual(image.GetScalarComponentAsFloat(3, 2, 1, 0), -1018.25)
        self.assertTrue(np.shares_memory(vtk_to_numpy(image.GetPointData().GetScalars()), source_ref()))
        del image
        gc.collect()
        self.assertIsNone(source_ref())

    def test_pipeline_retains_data_after_python_image_reference_is_released(self):
        volume = make_volume()
        source_ref = weakref.ref(volume.data)
        owner = VtkImage(volume)
        pipeline = vtkImageCast()
        pipeline.SetInputData(owner.image_data)
        del volume, owner
        gc.collect()
        self.assertIsNotNone(source_ref())
        self.assertEqual(pipeline.GetInput().GetScalarComponentAsFloat(3, 2, 1, 0), -1018.25)
        del pipeline
        gc.collect()
        self.assertIsNone(source_ref())

    def test_rejects_buffers_that_would_require_a_hidden_copy_or_unsafe_alias(self):
        volume = make_volume()
        readonly = volume.data.copy()
        readonly.setflags(write=False)
        unaligned = np.frombuffer(bytearray(97), dtype=np.float32, offset=1, count=24).reshape(2, 3, 4)
        arrays = [
            volume.data.astype(np.float64), volume.data.astype(np.int16),
            volume.data.astype(np.dtype(np.float32).newbyteorder("S")), volume.data[:, :, ::-1],
            np.asfortranarray(volume.data), readonly, unaligned,
            np.empty((0, 3, 4), dtype=np.float32), np.zeros((3, 4), dtype=np.float32),
            np.zeros((2, 3, 4, 1), dtype=np.float32),
        ]
        for data in arrays:
            with self.subTest(shape=data.shape, dtype=data.dtype, strides=data.strides):
                with self.assertRaises(VtkConversionError):
                    VtkImage(replace(volume, data=data))

    def test_rejects_invalid_geometry_and_non_hu_units(self):
        volume = make_volume()
        for geometry in (
            replace(volume.geometry, spacing=(0, 1, 1)),
            replace(volume.geometry, spacing=(-1, 1, 1)),
            replace(volume.geometry, spacing=(1, float('nan'), 1)),
            replace(volume.geometry, spacing=(1, 1)),
            replace(volume.geometry, origin=(0, 0, float('inf'))),
            replace(volume.geometry, origin=(0, 0)),
            replace(volume.geometry, direction=np.zeros((3, 3))),
            replace(volume.geometry, direction=np.eye(2)),
        ):
            with self.subTest(geometry=geometry):
                with self.assertRaises(VtkConversionError):
                    VtkImage(replace(volume, geometry=geometry))
        with self.assertRaises(VtkConversionError):
            VtkImage(replace(volume, units="US"))
