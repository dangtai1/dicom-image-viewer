"""Finite M11 mask benchmark on anonymous data; no rendering or DICOM files needed."""

import argparse
import gc
import hashlib
import json
from pathlib import Path
import resource
from time import perf_counter
import tracemalloc
import weakref

import numpy as np
from vtkmodules.vtkCommonDataModel import vtkImageData
from vtkmodules.util.numpy_support import numpy_to_vtk
from vtkmodules.vtkRenderingCore import vtkWindowToImageFilter

from medical_viewer.core.volume_mask import prepare_lasso_edit
from medical_viewer.rendering.clipping import snapshot_projection
from medical_viewer.rendering.scene import Scene
from medical_viewer.visualization.volume_renderer import VolumeRenderer


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--shape', nargs=3, type=int, default=(128, 256, 256), metavar=('Z', 'Y', 'X'))
    parser.add_argument('--output', type=Path)
    parser.add_argument('--render', action='store_true', help='Also measure 192px Composite/MIP frames including GPU readback')
    args = parser.parse_args()
    if min(args.shape) <= 0:
        parser.error('Shape must be positive')
    hu = np.full(args.shape, 40, dtype=np.float32)
    checksum = hashlib.sha256(hu).hexdigest()
    hu.flags.writeable = False
    image = vtkImageData()
    image.SetDimensions(*args.shape[::-1])
    image.SetSpacing(.7, .9, 1.2)
    image.GetPointData().SetScalars(numpy_to_vtk(hu.reshape(-1), deep=False))
    viewer = VolumeRenderer(Scene())
    try:
        viewer.set_input(image)
        viewer.set_preset('Soft Tissue')
        viewer.scene.render_window.SetSize(192, 192)
        def render_frames():
            result = {}
            for mode in ('composite', 'mip'):
                viewer.set_settings(mode, 1, (1, 1, 1), False)
                capture = vtkWindowToImageFilter()
                capture.SetInput(viewer.scene.render_window)
                capture.ReadFrontBufferOff()
                capture.ShouldRerenderOff()
                start = perf_counter()
                viewer.scene.render()
                capture.Update()  # Force completed readback, rather than timing asynchronous submission.
                result[mode] = round(perf_counter()-start, 3)
            return result
        baseline_frames = render_frames() if args.render else None
        camera = viewer.scene.renderer.GetActiveCamera()
        baseline_rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024
        angle = np.linspace(0, 2*np.pi, 129)[:-1]
        polygon = np.column_stack((.48+.25*np.cos(angle), .5+.32*np.sin(angle))).tolist()
        timings = []
        scratch_peak = 0
        for rotation in (0, 40, 70):
            camera.Azimuth(rotation)
            viewer.scene.renderer.ResetCameraClippingRange()
            projection = snapshot_projection(image, viewer.scene.renderer, viewer.actor, (1200, 800))
            tracemalloc.start()
            start = perf_counter()
            edit = prepare_lasso_edit(projection, polygon, 'remove_outside', visible=viewer.clipping.mask)
            prepared = perf_counter()
            _, peak = tracemalloc.get_traced_memory()
            tracemalloc.stop()
            scratch_peak = max(scratch_peak, peak)
            viewer.clipping.apply(edit)
            committed = perf_counter()
            timings.append({'prepare_s': round(prepared-start, 3), 'commit_s': round(committed-prepared, 3),
                            'removed_voxels': edit.removed_voxels, 'history_bytes': viewer.clipping.history_bytes,
                            'render_s': render_frames() if args.render else None})
        assert scratch_peak < hu.size/8 + 96*1024*1024, 'Projection allocated an unexpected full-volume scratch array'
        mask_ref = weakref.ref(viewer.clipping.mask)
        undo_start = perf_counter()
        viewer.clipping.undo()
        undo_s = perf_counter()-undo_start
        redo_start = perf_counter()
        viewer.clipping.redo()
        redo_s = perf_counter()-redo_start
        peak_rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024
        assert hashlib.sha256(hu).hexdigest() == checksum, 'HU changed'
        mask_bytes = viewer.clipping.mask.nbytes
        viewer.clipping.reset()
        gc.collect()
        assert mask_ref() is None, 'Reset retained a dense mask'
        assert viewer.mapper.GetMaskInput() is None
        report = {'shape': args.shape, 'voxels': hu.size, 'hu_bytes': hu.nbytes, 'mask_bytes': mask_bytes,
                  'projection_scratch_peak_bytes': scratch_peak, 'baseline_rss_bytes': baseline_rss,
                  'peak_rss_bytes': peak_rss, 'cuts': timings, 'undo_s': round(undo_s, 3),
                  'redo_s': round(redo_s, 3), 'hu_unchanged': True, 'reset_releases_mask': True,
                  'baseline_render_s': baseline_frames,
                  'scope': 'CPU projection/mask/history; optional 192px GPU render/readback; excludes browser transport'}
        text = json.dumps(report, indent=2)
        print(text)
        if args.output:
            args.output.write_text(text+'\n')
    finally:
        viewer.close()


if __name__ == '__main__':
    main()
