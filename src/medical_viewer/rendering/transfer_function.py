"""Build display-only VTK transfer functions on the original HU axis."""

from vtkmodules.vtkCommonDataModel import vtkPiecewiseFunction
from vtkmodules.vtkRenderingCore import vtkColorTransferFunction

from medical_viewer.presets.volume import VOLUME_PRESETS


def build_transfer_functions(preset_name, opacity, color):
    preset = VOLUME_PRESETS[preset_name]
    colors = vtkColorTransferFunction()
    colors.SetColorSpaceToRGB()
    for hu, r, g, b in preset["color"]:
        colors.AddRGBPoint(hu, r * color[0], g * color[1], b * color[2])
    alpha = vtkPiecewiseFunction()
    for hu, value in preset["opacity"]:
        alpha.AddPoint(hu, value * opacity)
    return colors, alpha
