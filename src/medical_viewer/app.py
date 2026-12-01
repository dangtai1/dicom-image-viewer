"""Application composition and Trame server lifecycle."""

from pathlib import Path

from trame.app import get_server
from trame_server.core import Server

from medical_viewer.config import AppConfig
from medical_viewer.controllers.dataset import DatasetController
from medical_viewer.controllers.mpr import MprController
from medical_viewer.controllers.volume import VolumeController
from medical_viewer.controllers.workspace import WorkspaceController
from medical_viewer.rendering.scene import Scene
from medical_viewer.ui.layout import build_layout
from medical_viewer.ui.state import initialize_state
from medical_viewer.visualization.mpr_viewer import MprViewer
from medical_viewer.visualization.volume_renderer import VolumeRenderer


class MedicalViewerApp:
    def __init__(self, config: AppConfig, server: Server | None = None) -> None:
        self.config = config
        self.server = get_server(server, client_type="vue3")
        self.server.enable_module({"serve": {"viewer-diagnostics": str(Path(__file__).parent / "ui/assets")},
                                   "scripts": ["viewer-diagnostics/profile.js", "viewer-diagnostics/lasso.js"],
                                   "styles": ["viewer-diagnostics/workspace.css"]})
        initialize_state(self.server.state, config)
        self.mpr = MprViewer()
        self.slice_viewer = self.mpr.viewers["axial"]
        self.scene = self.slice_viewer.scene
        self.volume_renderer = VolumeRenderer(Scene())
        self.workspace = WorkspaceController(self.server.state, self._render_views)
        self.slice = MprController(self.server.state, self.mpr, self.update_mpr_views)
        self.volume = VolumeController(self.server.state, self.volume_renderer, self.update_volume_view)
        self.dataset = DatasetController(self.server.state, on_loaded=self.set_image)
        self.ui, self.remote_views = build_layout(
            self.server,
            open_callback=self.dataset.open_patient,
            refresh_callback=self.dataset.refresh_patients,
            browse_callback=self.dataset.show_patient_browser,
            load_callback=self.dataset.load_selected_series,
            workspace=self.workspace,
            mpr=self.mpr, controller=self.slice,
            volume_renderer=self.volume_renderer, volume_controller=self.volume,
        )
        self.remote_view = self.remote_views["axial"]
        self.server.controller.on_server_ready.add(self.update_views)
        self.server.controller.on_server_exited.add(self.close)

    def set_image(self, image) -> None:
        self.slice.set_image(image)
        self.volume.set_image(image)

    def update_mpr_views(self, **_) -> None:
        self.workspace.render(self.mpr.viewers)

    def update_volume_view(self, **_) -> None:
        self.workspace.render(("volume",))

    def update_views(self, **_) -> None:
        self.workspace.render((*self.mpr.viewers, "volume"))

    def _render_views(self, names) -> None:
        for name in names:
            if self.server.protocol:
                viewer = self.volume_renderer if name == "volume" else self.mpr.viewers[name]
                viewer.scene.initialize()
            self.remote_views[name].update()

    def close(self, **_) -> None:
        self.workspace.close()
        self.volume.close()
        self.volume_renderer.close()
        self.mpr.close()
        self.dataset.close()

    def start(self) -> None:
        """Serve the application until the process is stopped."""
        self.server.start(
            host=self.config.host,
            port=self.config.port,
            open_browser=self.config.open_browser,
            timeout=0,
        )
