"""Regular volume geometry in millimetres and patient LPS coordinates.

Array axes and spacing are (slice, row, column). Direction matrix columns
follow those same axes; the affine maps a zero-based array index to LPS.
"""

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from medical_viewer.core.errors import DicomValidationError

POSITION_ATOL_MM = 1e-3
ORIENTATION_ATOL = 1e-4
SPACING_RTOL = 1e-3


@dataclass(frozen=True)
class VolumeGeometry:
    origin: tuple[float, float, float]
    spacing: tuple[float, float, float]
    direction: NDArray[np.float64]

    @property
    def affine(self) -> NDArray[np.float64]:
        matrix = np.eye(4)
        matrix[:3, :3] = self.direction @ np.diag(self.spacing)
        matrix[:3, 3] = self.origin
        return matrix

    def voxel_to_patient(self, index_zyx) -> NDArray[np.float64]:
        return np.asarray(self.origin) + self.direction @ (np.asarray(index_zyx) * self.spacing)

    def patient_to_voxel(self, point_lps) -> NDArray[np.float64]:
        return np.linalg.solve(self.affine[:3, :3], np.asarray(point_lps) - self.origin)


def geometry_from_slices(positions, orientation, pixel_spacing):
    """Return geometry and spatial sort indices; never guess missing geometry.

    Reject nonuniform, repeated, or in-plane-shifted slices. Oblique regular
    stacks are supported; gantry shear needs explicit resampling elsewhere.
    """
    try:
        positions = np.asarray(positions, dtype=np.float64)
        orientation = np.asarray(orientation, dtype=np.float64)
        pixel_spacing = np.asarray(pixel_spacing, dtype=np.float64)
    except (TypeError, ValueError) as error:
        raise DicomValidationError("Geometry must contain numeric values") from error

    if positions.ndim != 2 or positions.shape[1] != 3 or len(positions) < 2:
        raise DicomValidationError("A volume requires at least two 3D slice positions")
    if orientation.shape != (6,) or pixel_spacing.shape != (2,):
        raise DicomValidationError("Invalid ImageOrientationPatient or PixelSpacing dimensions")
    if not all(np.isfinite(a).all() for a in (positions, orientation, pixel_spacing)):
        raise DicomValidationError("Geometry contains non-finite values")
    if np.any(pixel_spacing <= 0):
        raise DicomValidationError("PixelSpacing must be positive")

    x, y = orientation[:3], orientation[3:]
    if (
        not np.isclose(np.linalg.norm(x), 1, atol=ORIENTATION_ATOL, rtol=0)
        or not np.isclose(np.linalg.norm(y), 1, atol=ORIENTATION_ATOL, rtol=0)
        or abs(np.dot(x, y)) > ORIENTATION_ATOL
    ):
        raise DicomValidationError("ImageOrientationPatient must have orthonormal direction cosines")
    x = x / np.linalg.norm(x)
    normal = np.cross(x, y)
    normal /= np.linalg.norm(normal)
    y = np.cross(normal, x)

    projections = positions @ normal
    order = np.argsort(projections, kind="stable")
    distances = projections[order] - projections[order[0]]
    gaps = np.diff(distances)
    if np.any(gaps <= POSITION_ATOL_MM):
        raise DicomValidationError("Series contains duplicate or indistinguishable slice positions")
    slice_spacing = float(np.median(gaps))
    if not np.allclose(gaps, slice_spacing, rtol=SPACING_RTOL, atol=POSITION_ATOL_MM):
        raise DicomValidationError("Nonuniform slice spacing; explicit resampling is required")
    if not np.allclose(
        distances, np.arange(len(order)) * slice_spacing,
        rtol=0, atol=POSITION_ATOL_MM + SPACING_RTOL * slice_spacing,
    ):
        raise DicomValidationError("Accumulated slice-spacing drift; resampling is required")
    origin = positions[order[0]]
    expected_positions = origin + distances[:, None] * normal
    if np.any(np.linalg.norm(positions[order] - expected_positions, axis=1) > POSITION_ATOL_MM):
        raise DicomValidationError("In-plane slice shift or gantry shear; resampling is required")

    direction = np.column_stack((normal, y, x))
    direction.setflags(write=False)
    return VolumeGeometry(
        origin=tuple(float(v) for v in origin),
        spacing=(slice_spacing, float(pixel_spacing[0]), float(pixel_spacing[1])),
        direction=direction,
    ), order
