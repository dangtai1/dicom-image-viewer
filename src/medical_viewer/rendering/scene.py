"""Offscreen VTK scene and resource lifecycle for remote rendering."""

import vtkmodules.vtkRenderingOpenGL2  # Register OpenGL/EGL rendering backends.
from vtkmodules.vtkRenderingCore import vtkRenderer, vtkRenderWindow, vtkRenderWindowInteractor


class Scene:
    def __init__(self) -> None:
        self.renderer = vtkRenderer()
        self.renderer.SetBackground(0, 0, 0)
        self.render_window = vtkRenderWindow()
        self.render_window.SetOffScreenRendering(1)
        self.render_window.SetMultiSamples(0)
        self.render_window.SetSize(768, 768)
        self.render_window.AddRenderer(self.renderer)
        self.interactor = vtkRenderWindowInteractor()
        self.interactor.SetRenderWindow(self.render_window)
        self._closed = False

    def initialize(self, **_) -> None:
        if not self._closed and not self.interactor.GetInitialized():
            self.interactor.Initialize()

    def render(self) -> None:
        self.render_window.Render()

    def close(self, **_) -> None:
        if self._closed:
            return
        self._closed = True
        style = self.interactor.GetInteractorStyle()
        if style is not None:
            style.RemoveAllObservers()
            style.SetDefaultRenderer(None)
        self.interactor.Disable()
        self.interactor.SetInteractorStyle(None)
        self.interactor.SetRenderWindow(None)
        self.renderer.RemoveAllViewProps()
        self.render_window.Finalize()
