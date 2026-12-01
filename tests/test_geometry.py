"""Volume geometry uses array indices (slice, row, column) and patient LPS."""

import unittest

import numpy as np

from medical_viewer.core.errors import DicomValidationError
from medical_viewer.core.geometry import geometry_from_slices


class GeometryTests(unittest.TestCase):
    def test_oblique_order_affine_and_inverse(self):
        c = np.sqrt(0.5)
        # Oblique normal has no patient-z component: sorting only by z fails.
        normal = np.array([c, -c, 0])
        origin = np.array([10, 20, 30])
        positions = [origin + normal * 4, origin, origin + normal * 2]
        geometry, order = geometry_from_slices(positions, [c, c, 0, 0, 0, 1], [0.7, 0.4])
        np.testing.assert_array_equal(order, [1, 2, 0])
        self.assertEqual(geometry.spacing, (2, 0.7, 0.4))
        expected = origin + normal * 2 + np.array([0, 0, 0.7]) + np.array([c, c, 0]) * 0.8
        np.testing.assert_allclose(geometry.voxel_to_patient([1, 1, 2]), expected)
        np.testing.assert_allclose(geometry.patient_to_voxel(expected), [1, 1, 2])
        np.testing.assert_allclose(geometry.affine @ [1, 1, 2, 1], [*expected, 1])

    def test_nonuniform_duplicate_and_shifted_slices_are_rejected(self):
        cases = [
            [[0, 0, 0], [0, 0, 1], [0, 0, 3]],
            [[0, 0, 0], [0, 0, 0]],
            [[0, 0, 0], [0.01, 0, 1]],
        ]
        for positions in cases:
            with self.subTest(positions=positions):
                with self.assertRaises(DicomValidationError):
                    geometry_from_slices(positions, [1, 0, 0, 0, 1, 0], [1, 1])

    def test_small_position_rounding_is_tolerated(self):
        geometry, _ = geometry_from_slices(
            [[0, 0, 0], [0, 0, 0.625], [0, 0, 1.250001]],
            [1, 0, 0, 0, 1, 0], [0.5, 0.5],
        )
        self.assertAlmostEqual(geometry.spacing[0], 0.625, places=5)

    def test_cumulative_spacing_drift_cannot_be_hidden_by_local_tolerance(self):
        zs = list(range(11)) + [10 + i * 1.0015 for i in range(1, 11)]
        with self.assertRaises(DicomValidationError):
            geometry_from_slices([[0, 0, z] for z in zs], [1, 0, 0, 0, 1, 0], [1, 1])

    def test_invalid_orientation_and_spacing_are_rejected(self):
        for orientation, spacing in [
            ([2, 0, 0, 0, 1, 0], [1, 1]),
            ([1, 0, 0, 1, 0, 0], [1, 1]),
            ([1, 0, 0], [1, 1]),
            ([1, 0, 0, 0, 1, 0], [-1, 1]),
        ]:
            with self.subTest(orientation=orientation, spacing=spacing):
                with self.assertRaises(DicomValidationError):
                    geometry_from_slices([[0, 0, 0], [0, 0, 1]], orientation, spacing)
