"""3D display settings and camera actions, independent of the MPR state."""

from medical_viewer.rendering.interaction import configure_volume_interaction


class VolumeController:
    def __init__(self, state, viewer, request_render):
        self.state = state
        self.viewer = viewer
        self._request_render = request_render
        self._mouse_mode = "rotate"
        state.change("clip_enabled", "clip_orientation", "clip_position", "clip_inverted")(self.set_clipping)
        state.change("volume_preset")(self.apply_preset)
        state.change("volume_mouse_mode")(self.set_mouse_mode)
        state.change("volume_render_mode", "volume_opacity", "volume_red", "volume_green",
                     "volume_blue", "volume_shading")(self.set_settings)
        configure_volume_interaction(viewer.scene.interactor, viewer.scene.renderer,
                                     on_end=self.sync_camera, mouse_mode=lambda: self._mouse_mode,
                                     on_reset=self.reset_camera, on_clip=self.drag_clipping)

    def _sync_state(self):
        with self.state:
            clip = self.viewer.clipping
            self.state.clip_enabled = clip.enabled
            self.state.clip_orientation = clip.orientation
            self.state.clip_position = clip.position
            self.state.clip_inverted = clip.inverted
            self.state.clip_min, self.state.clip_max = clip.limits
            self.state.volume_preset = self.viewer.preset_name
            self.state.volume_mouse_mode = self._mouse_mode
            self.state.volume_render_mode = self.viewer.render_mode
            self.state.volume_opacity = self.viewer.opacity
            self.state.volume_red, self.state.volume_green, self.state.volume_blue = self.viewer.color
            self.state.volume_shading = self.viewer.shading
            self.state.volume_zoom_percent = round(self.viewer.zoom_percent, 1)

    def set_image(self, image):
        self.viewer.set_input(image)
        self._mouse_mode = "rotate"
        with self.state:
            self.state.volume_ready = True
            self._sync_state()
        self._request_render()

    def set_mouse_mode(self, volume_mouse_mode, **_):
        if (self.viewer.image_data is not None and not self.state.dataset_busy
                and volume_mouse_mode in ("rotate", "pan", "zoom", "clip")):
            self._mouse_mode = volume_mouse_mode
        self._sync_state()

    def apply_preset(self, volume_preset, **_):
        before = self.viewer.preset_name, self.viewer.settings
        if self.viewer.image_data is not None and not self.state.dataset_busy:
            try:
                self.viewer.set_preset(volume_preset)
            except (TypeError, ValueError):
                self._sync_state()
                return
        self._sync_state()
        if (self.viewer.preset_name, self.viewer.settings) != before:
            self._request_render()

    def set_settings(self, volume_render_mode, volume_opacity, volume_red, volume_green,
                     volume_blue, volume_shading, **_):
        before = self.viewer.settings
        if self.viewer.image_data is not None and not self.state.dataset_busy:
            try:
                self.viewer.set_settings(volume_render_mode, volume_opacity,
                                         (volume_red, volume_green, volume_blue), volume_shading)
            except (TypeError, ValueError, OverflowError):
                self._sync_state()
                return
        self._sync_state()
        if self.viewer.settings != before:
            self._request_render()

    def sync_camera(self, **_):
        self._sync_state()

    def zoom_in(self, **_):
        self._zoom(1.2)

    def zoom_out(self, **_):
        self._zoom(1 / 1.2)

    def _zoom(self, factor):
        if self.viewer.image_data is not None and not self.state.dataset_busy:
            self.viewer.zoom(factor)
            self._sync_state()
            self._request_render()

    def reset_camera(self, **_):
        if self.viewer.image_data is not None and not self.state.dataset_busy:
            self.viewer.reset_camera()
            self._sync_state()
            self._request_render()

    def set_clipping(self, clip_enabled, clip_orientation, clip_position, clip_inverted, **_):
        clip = self.viewer.clipping
        before = clip.enabled, clip.orientation, clip.position, clip.inverted
        if self.viewer.image_data is not None and not self.state.dataset_busy:
            try:
                if clip_orientation != clip.orientation and clip_orientation in ("Axial", "Coronal", "Sagittal"):
                    axis = {"Axial": 2, "Coronal": 1, "Sagittal": 0}[clip_orientation]
                    clip_position = sum(self.viewer.image_data.GetBounds()[2*axis:2*axis+2])/2
                clip.configure(clip_enabled, clip_orientation, clip_position, clip_inverted)
            except (ValueError, TypeError, OverflowError):
                self._sync_state()
                return
        self._sync_state()
        if before != (clip.enabled, clip.orientation, clip.position, clip.inverted):
            self._request_render()

    def drag_clipping(self, dy):
        clip = self.viewer.clipping
        if clip.enabled and not self.state.dataset_busy:
            height = max(self.viewer.scene.render_window.GetSize()[1], 1)
            low, high = clip.limits
            self.set_clipping(True, clip.orientation, clip.position + dy*(high-low)/height, clip.inverted)

    def reset_clipping(self, **_):
        if self.viewer.image_data is not None and not self.state.dataset_busy:
            self.viewer.clipping.reset()
            self._sync_state()
            self._request_render()
