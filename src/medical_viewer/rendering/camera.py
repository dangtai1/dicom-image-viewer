"""Parallel camera framing for a native CT slice in patient coordinates."""

import numpy as np


def fit_slice_camera(renderer, image, slice_index: int) -> float:
    extent = image.GetExtent()
    center = [0.0, 0.0, 0.0]
    image.TransformContinuousIndexToPhysicalPoint(
        ((extent[0] + extent[1]) / 2, (extent[2] + extent[3]) / 2, slice_index), center,
    )
    direction = image.GetDirectionMatrix()
    normal = np.array([direction.GetElement(r, 2) for r in range(3)])
    row_direction = np.array([direction.GetElement(r, 1) for r in range(3)])
    dimensions = image.GetDimensions()
    spacing = image.GetSpacing()
    width, height = dimensions[0] * spacing[0], dimensions[1] * spacing[1]
    viewport_width, viewport_height = renderer.GetSize()
    aspect = max(viewport_width, 1) / max(viewport_height, 1)
    scale = 0.525 * max(height, width / aspect)
    camera = renderer.GetActiveCamera()
    camera.ParallelProjectionOn()
    camera.SetFocalPoint(*center)
    camera.SetPosition(*(np.asarray(center) - normal * (2 * max(width, height, 1))))
    camera.SetViewUp(*(-row_direction))
    camera.SetParallelScale(scale)
    renderer.ResetCameraClippingRange()
    return scale


def follow_slice_camera(renderer, image, delta: int) -> None:
    direction = image.GetDirectionMatrix()
    normal = np.array([direction.GetElement(r, 2) for r in range(3)])
    offset = normal * image.GetSpacing()[2] * delta
    camera = renderer.GetActiveCamera()
    camera.SetPosition(*(np.asarray(camera.GetPosition()) + offset))
    camera.SetFocalPoint(*(np.asarray(camera.GetFocalPoint()) + offset))
    renderer.ResetCameraClippingRange()
