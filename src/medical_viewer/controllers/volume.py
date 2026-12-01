"""3D display settings and camera actions, independent of the MPR state."""

import asyncio
import threading
from time import perf_counter
from uuid import uuid4

import numpy as np

from medical_viewer.core.volume_mask import ClipCancelled, prepare_lasso_edit
from medical_viewer.rendering.clipping import snapshot_projection
from medical_viewer.rendering.interaction import configure_volume_interaction


class VolumeController:
    def __init__(self, state, viewer, request_render):
        self.state = state
        self.viewer = viewer
        self._request_render = request_render
        self._mouse_mode = "rotate"
        self._operation = "remove_inside"
        self._closed = False
        self._epoch = 0
        self._gesture = None
        self._cancel = None
        state.change("clip_operation")(self.set_clip_operation)
        state.change("volume_preset")(self.apply_preset)
        state.change("volume_mouse_mode")(self.set_mouse_mode)
        state.change("volume_render_mode", "volume_opacity", "volume_red", "volume_green",
                     "volume_blue", "volume_shading")(self.set_settings)
        configure_volume_interaction(viewer.scene.interactor, viewer.scene.renderer,
                                     on_end=self.sync_camera, mouse_mode=lambda: self._mouse_mode,
                                     on_reset=self.reset_camera)

    def _sync_state(self):
        with self.state:
            clip = self.viewer.clipping
            self.state.clip_operation = self._operation
            self.state.clip_undo_count = clip.undo_count
            self.state.clip_redo_count = clip.redo_count
            self.state.clip_removed_voxels = clip.removed_voxels
            self.state.clip_history_limited = clip.history_limited
            self.state.volume_preset = self.viewer.preset_name
            self.state.volume_mouse_mode = self._mouse_mode
            self.state.volume_render_mode = self.viewer.render_mode
            self.state.volume_opacity = self.viewer.opacity
            self.state.volume_red, self.state.volume_green, self.state.volume_blue = self.viewer.color
            self.state.volume_shading = self.viewer.shading
            self.state.volume_zoom_percent = round(self.viewer.zoom_percent, 1)

    def set_image(self, image):
        self._invalidate_lasso()
        self.viewer.set_input(image)
        self._mouse_mode = "rotate"
        with self.state:
            self.state.volume_ready = True
            self._sync_state()
        self._request_render()

    def set_mouse_mode(self, volume_mouse_mode, **_):
        if (self.viewer.image_data is not None and not self._blocked()
                and volume_mouse_mode in ("rotate", "pan", "zoom", "lasso")):
            self._mouse_mode = volume_mouse_mode
            if volume_mouse_mode == "lasso":
                self.state.panel_3d = "clipping"
        self._sync_state()

    def apply_preset(self, volume_preset, **_):
        before = self.viewer.preset_name, self.viewer.settings
        if self.viewer.image_data is not None and not self._blocked():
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
        if self.viewer.image_data is not None and not self._blocked():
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
        if self.viewer.image_data is not None and not self._blocked():
            self.viewer.zoom(factor)
            self._sync_state()
            self._request_render()

    def reset_camera(self, **_):
        if self.viewer.image_data is not None and not self._blocked():
            self.viewer.reset_camera()
            self._sync_state()
            self._request_render()

    def _blocked(self):
        return self._closed or self.state.dataset_busy or self.state.clip_busy or self.state.clip_drawing

    def _invalidate_lasso(self):
        self._epoch += 1
        if self._cancel is not None:
            self._cancel.set()
        self._cancel = self._gesture = None
        with self.state:
            self.state.clip_busy = False
            self.state.clip_drawing = False
            self.state.clip_error = ""
            self.state.clip_notice = ""

    def set_clip_operation(self, clip_operation, **_):
        if not self._blocked() and clip_operation in ("remove_inside", "remove_outside"):
            self._operation = clip_operation
        self._sync_state()

    def begin_lasso(self, width, height):
        if (self._blocked() or self.viewer.image_data is None or self._mouse_mode != "lasso"
                or self.state.patient_browser_visible or self.state.active_workspace != "3d"):
            return None
        try:
            if int(width) != width or int(height) != height:
                raise ValueError("Viewport dimensions must be integers")
            projection = snapshot_projection(self.viewer.image_data, self.viewer.scene.renderer,
                                             self.viewer.actor, (int(width), int(height)))
        except (ValueError, TypeError, OverflowError) as error:
            with self.state:
                self.state.clip_error = str(error)
            return None
        token = uuid4().hex
        self._gesture = token, projection, self._epoch, self._operation
        with self.state:
            self.state.clip_drawing = True
            self.state.clip_error = ""
            self.state.clip_notice = ""
        return token

    def cancel_lasso(self, token):
        if self._gesture is not None and self._gesture[0] == token:
            self._gesture = None
            with self.state:
                self.state.clip_drawing = False

    async def apply_lasso(self, token, points):
        if self._closed or self.state.dataset_busy or self.state.clip_busy or self._gesture is None or self._gesture[0] != token:
            return False
        _, projection, epoch, operation = self._gesture
        self._gesture = None
        current = snapshot_projection(self.viewer.image_data, self.viewer.scene.renderer, self.viewer.actor, projection.viewport)
        if epoch != self._epoch or not np.allclose(current.index_to_clip, projection.index_to_clip, rtol=1e-10, atol=1e-10):
            with self.state:
                self.state.clip_drawing = False
                self.state.clip_error = "Góc nhìn đã thay đổi. Hãy vẽ lại đường bao."
            return False
        cancel = self._cancel = threading.Event()
        with self.state:
            self.state.clip_drawing = False
            self.state.clip_busy = True
        clip = self.viewer.clipping
        baseline = None if clip.mask is None else clip.mask.view()
        if baseline is not None:
            baseline.flags.writeable = False
        changed = False
        started = perf_counter()
        try:
            edit = await asyncio.to_thread(prepare_lasso_edit, projection, points, operation, visible=baseline, cancel=cancel)
            if self._closed or epoch != self._epoch or cancel.is_set():
                return False
            changed = clip.apply(edit)
            self.state.clip_last_ms = round((perf_counter()-started)*1000, 1)
            self.state.clip_notice = "" if changed else "Đường bao không thay đổi vùng đang hiển thị."
        except ClipCancelled:
            return False
        except MemoryError:
            if not self._closed and epoch == self._epoch:
                self.state.clip_error = "Không đủ bộ nhớ để cắt volume. Vùng cắt trước đó được giữ nguyên."
        except ValueError as error:
            if not self._closed and epoch == self._epoch:
                self.state.clip_error = str(error)
        finally:
            if self._cancel is cancel:
                self._cancel = None
                with self.state:
                    self.state.clip_busy = False
                    self._sync_state()
        if changed:
            self._request_render()
        return changed

    def _history_action(self, action):
        if self.viewer.image_data is None or self._blocked():
            return
        try:
            changed = action()
        except MemoryError:
            with self.state:
                self.state.clip_error = "Không đủ bộ nhớ để khôi phục vùng cắt."
            return
        with self.state:
            self.state.clip_error = ""
            self.state.clip_notice = ""
            self._sync_state()
        if changed:
            self._request_render()

    def undo_clipping(self, **_):
        self._history_action(self.viewer.clipping.undo)

    def redo_clipping(self, **_):
        self._history_action(self.viewer.clipping.redo)

    def reset_clipping(self, **_):
        if self.viewer.image_data is not None and not self._closed and not self.state.dataset_busy:
            self._invalidate_lasso()
            self.viewer.clipping.reset()
            self._sync_state()
            self._request_render()

    def close(self, **_):
        self._closed = True
        self._invalidate_lasso()
