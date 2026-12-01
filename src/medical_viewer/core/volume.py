"""A reconstructed HU volume, without Trame or VTK dependencies."""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from medical_viewer.core.geometry import VolumeGeometry


@dataclass(frozen=True)
class Volume:
    data: NDArray[np.float32]
    geometry: VolumeGeometry
    series_uid: str
    frame_of_reference_uid: str
    source_files: tuple[Path, ...]
    units: str = "HU"
