"""One display-only clipping half-space in patient LPS millimetres."""
import numpy as np
from vtkmodules.vtkCommonDataModel import vtkPlane

CLIPPING_AXES = {'Axial': 2, 'Coronal': 1, 'Sagittal': 0}

class ClippingManager:
    def __init__(self, mapper):
        self.mapper = mapper
        self.plane = vtkPlane()
        self.image = None
        self.enabled = False
        self.orientation = 'Axial'
        self.position = 0.
        self.inverted = False

    @property
    def limits(self):
        if self.image is None:
            return (0., 0.)
        axis = CLIPPING_AXES[self.orientation]
        return self.image.GetBounds()[2*axis:2*axis+2]

    def set_input(self, image):
        self.image = image
        self.reset()

    def reset(self):
        self.configure(False, 'Axial', sum(self.image.GetBounds()[4:6])/2 if self.image else 0., False)

    def configure(self, enabled, orientation, position, inverted):
        if not isinstance(enabled, bool) or not isinstance(inverted, bool):
            raise ValueError('Clipping flags must be boolean')
        if not isinstance(orientation, str) or orientation not in CLIPPING_AXES:
            raise ValueError('Unknown LPS clipping orientation')
        position = float(position)
        if not np.isfinite(position):
            raise ValueError('Clipping position must be finite')
        axis = CLIPPING_AXES[orientation]
        bounds = self.image.GetBounds() if self.image else (0.,)*6
        position = float(np.clip(position, bounds[2*axis], bounds[2*axis+1]))
        self.enabled, self.orientation, self.position, self.inverted = enabled, orientation, position, inverted
        origin = np.array(bounds).reshape(3,2).mean(axis=1)
        origin[axis] = position
        normal = np.eye(3)[axis] * (-1 if inverted else 1)
        self.plane.SetOrigin(*origin)
        self.plane.SetNormal(*normal)
        if self.mapper.GetClippingPlanes() is not None:
            self.mapper.RemoveClippingPlane(self.plane)
        if enabled and self.image is not None:
            self.mapper.AddClippingPlane(self.plane)
