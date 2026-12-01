"""Display-only binary volume masks and bounded compressed Undo/Redo history."""

import zlib

import numpy as np
from vtkmodules.util.numpy_support import numpy_to_vtk
from vtkmodules.vtkCommonCore import VTK_UNSIGNED_CHAR
from vtkmodules.vtkCommonDataModel import vtkImageData

from medical_viewer.core.volume_mask import LassoProjection

# Decode bits into the exact 0/255 values required by VTK's binary GPU mask.
_UNPACK = np.unpackbits(np.arange(256, dtype=np.uint8)[:, None], axis=1, bitorder='little') * np.uint8(255)


def _matrix(matrix):
    return np.array([[matrix.GetElement(i, j) for j in range(4)] for i in range(4)])


def snapshot_projection(image, renderer, actor, viewport):
    width, height = viewport
    if not width or not height:
        raise ValueError('A nonempty viewport is required')
    camera = renderer.GetActiveCamera()
    world_to_clip = _matrix(camera.GetCompositeProjectionTransformMatrix(width/height, 0, 1))
    transform = world_to_clip @ _matrix(actor.GetMatrix()) @ _matrix(image.GetIndexToPhysicalMatrix())
    extent = image.GetExtent()
    return LassoProjection(tuple(image.GetDimensions()[::-1]), (extent[0], extent[2], extent[4]), transform, tuple(viewport))


class FreeformClipping:
    def __init__(self, mapper, render_window, *, max_steps=32, max_history_bytes=64*1024*1024):
        self.mapper = mapper
        self.render_window = render_window
        self.image = None
        self._mask = None
        self._mask_image = None
        self._undo = []
        self._redo = []
        self.max_steps = max_steps
        self.max_history_bytes = max_history_bytes
        self.history_limited = False
        self.removed_voxels = 0

    @property
    def mask(self):
        return self._mask

    @property
    def can_undo(self):
        return bool(self._undo)

    @property
    def can_redo(self):
        return bool(self._redo)

    @property
    def undo_count(self):
        return len(self._undo)

    @property
    def redo_count(self):
        return len(self._redo)

    @property
    def history_bytes(self):
        return sum(len(edit.data) for edit in (*self._undo, *self._redo))

    def set_input(self, image):
        self.reset()
        self.image = image

    def _decode(self, edit):
        if self.image is None or edit.voxel_count != self.image.GetNumberOfPoints():
            raise ValueError('Clipping edit belongs to another volume')
        raw = zlib.decompress(edit.data)
        if len(raw) != (edit.voxel_count+7)//8:
            raise ValueError('Invalid clipping history')
        # Allocate all scratch before changing the displayed mask. np.take's
        # clip mode writes into this buffer without allocating a volume copy.
        scratch = np.empty(min(len(raw), 32768)*8, dtype=np.uint8)
        return np.frombuffer(raw, dtype=np.uint8), scratch

    def _toggle(self, raw, scratch):
        flat = self._mask.reshape(-1)
        step = len(scratch)//8
        for start in range(0, len(raw), step):
            end = min(len(raw), start+step)
            target = scratch[:(end-start)*8].reshape(-1, 8)
            np.take(_UNPACK, raw[start:end], axis=0, out=target, mode='clip')
            count = min((end-start)*8, len(flat)-start*8)
            np.bitwise_xor(flat[start*8:start*8+count], scratch[:count], out=flat[start*8:start*8+count])
        self._mask_image.GetPointData().GetScalars().Modified()
        self._mask_image.Modified()

    def apply(self, edit):
        if edit.removed_voxels == 0:
            return False
        if len(edit.data) > self.max_history_bytes:
            raise ValueError('Vùng cắt vượt giới hạn bộ nhớ Undo')
        raw, scratch = self._decode(edit)
        history = self._undo + [edit]
        limited = self.history_limited
        while len(history) > self.max_steps or sum(len(item.data) for item in history) > self.max_history_bytes:
            history.pop(0)
            limited = True
        if self._mask is None:
            mask = np.full(self.image.GetDimensions()[::-1], 255, dtype=np.uint8)
            vtk_mask = vtkImageData()
            vtk_mask.CopyStructure(self.image)
            scalars = numpy_to_vtk(mask.reshape(-1), deep=False, array_type=VTK_UNSIGNED_CHAR)
            scalars.SetName('Visibility')
            vtk_mask.GetPointData().SetScalars(scalars)
            self._mask, self._mask_image = mask, vtk_mask
        self._toggle(raw, scratch)
        self._undo, self._redo = history, []
        self.history_limited = limited
        self.removed_voxels += edit.removed_voxels
        self.mapper.SetMaskTypeToBinary()
        self.mapper.SetMaskInput(self._mask_image)
        return True

    def undo(self):
        if not self._undo:
            return False
        edit = self._undo[-1]
        raw, scratch = self._decode(edit)
        undo, redo = self._undo[:-1], self._redo + [edit]
        self._toggle(raw, scratch)
        self._undo, self._redo = undo, redo
        self.removed_voxels -= edit.removed_voxels
        return True

    def redo(self):
        if not self._redo:
            return False
        edit = self._redo[-1]
        raw, scratch = self._decode(edit)
        undo, redo = self._undo + [edit], self._redo[:-1]
        self._toggle(raw, scratch)
        self._undo, self._redo = undo, redo
        self.removed_voxels += edit.removed_voxels
        return True

    def reset(self):
        self.mapper.SetMaskInput(None)
        if self._mask_image is not None:
            # VTK's internal mask texture retains the NumPy-backed vtkImageData
            # even after SetMaskInput(None), including after another Render().
            self.mapper.ReleaseGraphicsResources(self.render_window)
        self._mask = self._mask_image = None
        self._undo, self._redo = [], []
        self.history_limited = False
        self.removed_voxels = 0

    def close(self):
        self.reset()
        self.image = None
        self.mapper = None
        self.render_window = None
