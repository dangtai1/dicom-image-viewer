"""One shared vtkImageData per loaded Volume, without copying its voxels."""

import numpy as np
from vtkmodules.util.numpy_support import numpy_to_vtk
from vtkmodules.vtkCommonCore import VTK_FLOAT
from vtkmodules.vtkCommonDataModel import vtkImageData

from medical_viewer.core.volume import Volume


class VtkConversionError(ValueError):
    """A Volume cannot safely be exposed as a shared VTK image."""


class VtkImage:
    """Own the source Volume and the image shared by visualization pipelines.

    The loader supplies writable, aligned, C-contiguous native float32 data.
    Reject other buffers explicitly rather than letting numpy_to_vtk make a
    hidden copy or cast. Geometry conversion only copies small metadata.
    """

    def __init__(self, volume: Volume) -> None:
        data = volume.data
        if not isinstance(data, np.ndarray) or data.dtype != np.dtype(np.float32):
            raise VtkConversionError("Volume.data must be a native float32 NumPy array")
        if data.ndim != 3 or any(size == 0 for size in data.shape):
            raise VtkConversionError("Volume.data must be a nonempty 3D array")
        if not data.flags.c_contiguous or not data.flags.aligned or not data.flags.writeable:
            raise VtkConversionError("Shared VTK input requires C-contiguous, aligned, writable voxels")

        try:
            origin = np.asarray(volume.geometry.origin, dtype=np.float64)
            spacing = np.asarray(volume.geometry.spacing, dtype=np.float64)
            direction = np.asarray(volume.geometry.direction, dtype=np.float64)
        except (TypeError, ValueError) as error:
            raise VtkConversionError("Volume geometry must contain numeric values") from error
        if origin.shape != (3,) or spacing.shape != (3,) or direction.shape != (3, 3):
            raise VtkConversionError("Invalid origin, spacing or direction dimensions")
        if not all(np.isfinite(a).all() for a in (origin, spacing, direction)):
            raise VtkConversionError("Volume geometry must be finite")
        if np.any(spacing <= 0):
            raise VtkConversionError("Volume spacing must be positive")
        if not np.allclose(direction.T @ direction, np.eye(3), atol=1e-4, rtol=0):
            raise VtkConversionError("Volume direction must be orthonormal")
        if volume.units != "HU":
            raise VtkConversionError("VTK CT input must have HU units")

        # C order already makes column/i/x the fastest-moving scalar index.
        # reshape returns a view here because the buffer was checked above.
        scalars = numpy_to_vtk(data.reshape(-1), deep=False, array_type=VTK_FLOAT)
        scalars.SetName("HU")
        image = vtkImageData()
        image.SetDimensions(*data.shape[::-1])
        image.SetSpacing(*spacing[::-1])
        image.SetOrigin(*origin)
        image.SetDirectionMatrix(tuple(direction[:, ::-1].reshape(-1)))
        image.GetPointData().SetScalars(scalars)

        # Keep the array alive even if a caller retains only image_data after
        # releasing this owner. This is a Python reference, not a voxel copy.
        image._numpy_owner = data
        self.volume = volume
        self.image_data = image
