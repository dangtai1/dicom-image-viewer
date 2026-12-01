"""Workspace navigation and the single visibility gate for remote rendering."""

PLANES = ("axial", "coronal", "sagittal")
PANELS = {"2d": ("window", "projection", "help"), "3d": ("appearance", "clipping", "help")}


class WorkspaceController:
    def __init__(self, state, render_views):
        self.state = state
        self._render_views = render_views
        self._visible = ()
        self._closed = False
        state.change("active_workspace", "mpr_layout", "patient_browser_visible",
                     "slice_ready", "volume_ready", "dataset_busy")(self.refresh_visibility)

    def refresh_visibility(self, **_):
        if self._closed:
            return
        visible = ()
        if not self.state.patient_browser_visible and not self.state.dataset_busy:
            if self.state.active_workspace == "2d" and self.state.slice_ready:
                visible = PLANES if self.state.mpr_layout == "overview" else (self.state.mpr_layout,)
            elif self.state.active_workspace == "3d" and self.state.volume_ready:
                visible = ("volume",)
        if visible != self._visible:
            self._visible = visible
            self.state.visible_views = list(visible)
            self.render(visible)

    def render(self, names):
        if not self._closed:
            visible = tuple(name for name in names if name in self._visible)
            if visible:
                self._render_views(visible)

    def select_workspace(self, name, **_):
        if not self._closed and not self.state.dataset_busy and not self.state.clip_busy and not self.state.clip_drawing and name in PANELS:
            with self.state:
                self.state.active_workspace = name

    def expand_plane(self, name, **_):
        if not self._closed and not self.state.dataset_busy and not self.state.clip_busy and not self.state.clip_drawing and name in PLANES:
            with self.state:
                self.state.active_plane = name
                self.state.mpr_layout = name

    def focus_plane(self, name, **_):
        if not self._closed and name in PLANES:
            self.state.active_plane = name

    def show_overview(self, **_):
        if not self._closed and not self.state.dataset_busy and not self.state.clip_busy and not self.state.clip_drawing:
            with self.state:
                self.state.mpr_layout = "overview"

    def toggle_panel(self, name, **_):
        if self._closed or self.state.dataset_busy or self.state.clip_busy or self.state.clip_drawing:
            return
        workspace = self.state.active_workspace
        if name in PANELS[workspace]:
            key = f"panel_{workspace}"
            with self.state:
                self.state[key] = "" if self.state[key] == name else name

    def close(self):
        self._closed = True
        self._visible = ()
        self.state.visible_views = []
