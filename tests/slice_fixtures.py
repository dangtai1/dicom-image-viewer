"""Small HU stacks for headless slice-pipeline tests."""

import numpy as np

from medical_viewer.core.geometry import VolumeGeometry
from medical_viewer.core.volume import Volume
from medical_viewer.rendering.vtk_image import VtkImage


def make_slice_image(*, oblique=False):
    data = np.empty((3, 32, 48), dtype=np.float32)
    for k, value in enumerate((-160, 40, 240)):
        data[k] = value
    c = np.sqrt(0.5)
    if oblique:
        x, y, z = [c, 0, c], [0, 1, 0], [-c, 0, c]
    else:
        x, y, z = [1, 0, 0], [0, 1, 0], [0, 0, 1]
    geometry = VolumeGeometry(
        origin=(10, -20, 30), spacing=(2.5, 0.8, 0.45),
        direction=np.column_stack((z, y, x)),
    )
    return VtkImage(Volume(data, geometry, "synthetic-series", "synthetic-frame", ())).image_data
