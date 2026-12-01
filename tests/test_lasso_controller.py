"""Atomic asynchronous lasso gestures, camera snapshots and cancellation."""

import asyncio
import threading
import unittest
from unittest.mock import patch

import numpy as np
from trame_server.core import Server

from medical_viewer.config import AppConfig
from medical_viewer.controllers.volume import VolumeController
from medical_viewer.core.volume_mask import prepare_lasso_edit
from medical_viewer.rendering.scene import Scene
from medical_viewer.ui.state import initialize_state
from medical_viewer.visualization.volume_renderer import VolumeRenderer
from test_volume_rendering import make_volume_image
from test_freeform_clipping import FULL, LEFT


class LassoControllerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        server = Server(client_type='vue3')
        self.state = server.state
        initialize_state(self.state, AppConfig())
        self.viewer = VolumeRenderer(Scene())
        self.viewer.scene.render_window.SetSize(192, 192)
        self.frames = 0
        self.controller = VolumeController(self.state, self.viewer, self.frame)
        self.addCleanup(self.viewer.close)
        self.addCleanup(self.controller.close)
        self.state.ready()
        self.controller.set_image(make_volume_image())
        with self.state:
            self.state.patient_browser_visible = False
            self.state.active_workspace = '3d'
            self.state.volume_mouse_mode = 'lasso'

    def frame(self):
        self.frames += 1

    async def cut(self, points=LEFT):
        token = self.controller.begin_lasso(192, 192)
        self.assertIsInstance(token, str)
        return await self.controller.apply_lasso(token, points)

    async def test_begin_apply_undo_redo_reset_and_no_mask_in_browser_state(self):
        self.assertEqual(self.state.panel_3d, 'clipping')
        self.assertTrue(await self.cut())
        self.assertGreater(self.state.clip_removed_voxels, 0)
        self.assertEqual(self.state.clip_undo_count, 1)
        self.assertFalse(self.state.clip_busy)
        self.assertFalse(self.state.clip_drawing)
        first = self.viewer.clipping.mask.copy()
        self.controller.undo_clipping()
        self.assertEqual(self.state.clip_redo_count, 1)
        self.assertEqual(self.state.clip_removed_voxels, 0)
        self.controller.redo_clipping()
        np.testing.assert_array_equal(self.viewer.clipping.mask, first)
        self.controller.reset_clipping()
        self.assertIsNone(self.viewer.clipping.mask)
        self.assertEqual(self.state.clip_undo_count, 0)
        self.assertEqual(self.state.clip_redo_count, 0)
        self.assertNotIn('clip_mask', self.state.to_dict())
        self.assertNotIn('clip_points', self.state.to_dict())

    async def test_mode_remove_outside_and_repeated_cut_is_not_an_extra_history_step(self):
        with self.state:
            self.state.clip_operation = 'remove_outside'
        self.assertTrue(await self.cut())
        self.assertFalse(await self.cut())
        self.assertEqual(self.state.clip_undo_count, 1)
        self.assertEqual(self.state.clip_error, '')

    async def test_invalid_cancelled_stale_camera_and_stale_tokens_leave_volume_unchanged(self):
        token = self.controller.begin_lasso(192, 192)
        self.controller.cancel_lasso(token)
        self.assertFalse(await self.controller.apply_lasso(token, LEFT))
        token = self.controller.begin_lasso(192, 192)
        self.viewer.scene.renderer.GetActiveCamera().Azimuth(15)
        self.assertFalse(await self.controller.apply_lasso(token, LEFT))
        self.assertTrue(self.state.clip_error)
        self.assertIsNone(self.viewer.clipping.mask)
        self.assertFalse(await self.cut([[0, 0], [1, 1]]))
        self.assertTrue(self.state.clip_error)
        self.assertFalse(self.state.clip_drawing)
        self.assertFalse(self.state.clip_busy)
        self.assertIsNone(self.viewer.clipping.mask)

    async def test_allocation_failure_preserves_mask_history_and_releases_busy_state(self):
        await self.cut()
        original = self.viewer.clipping.mask.copy()
        history = self.viewer.clipping.history_bytes
        with patch('medical_viewer.controllers.volume.prepare_lasso_edit', side_effect=MemoryError):
            self.assertFalse(await self.cut(FULL))
        np.testing.assert_array_equal(self.viewer.clipping.mask, original)
        self.assertEqual(self.viewer.clipping.history_bytes, history)
        self.assertTrue(self.state.clip_error)
        self.assertFalse(self.state.clip_busy)

    async def test_ui_remains_responsive_and_overlapping_actions_cannot_change_camera(self):
        entered, release = threading.Event(), threading.Event()
        original = self.viewer.scene.renderer.GetActiveCamera().GetPosition()
        def slow(*args, **kwargs):
            entered.set()
            if not release.wait(5):
                raise RuntimeError('Worker timeout')
            return prepare_lasso_edit(*args, **kwargs)
        with patch('medical_viewer.controllers.volume.prepare_lasso_edit', side_effect=slow):
            token = self.controller.begin_lasso(192, 192)
            task = asyncio.create_task(self.controller.apply_lasso(token, LEFT))
            try:
                self.assertTrue(await asyncio.to_thread(entered.wait, 2))
                self.assertTrue(self.state.clip_busy)
                await asyncio.wait_for(asyncio.sleep(.01), .2)
                self.assertIsNone(self.controller.begin_lasso(192, 192))
                self.controller.zoom_in()
                self.controller.reset_camera()
                self.controller.undo_clipping()
                self.assertEqual(self.viewer.scene.renderer.GetActiveCamera().GetPosition(), original)
            finally:
                release.set()
                self.assertTrue(await task)

    async def test_close_or_reload_during_worker_cannot_commit_old_mask(self):
        for action in ('reload', 'close'):
            if action == 'close':
                self.controller.set_image(make_volume_image())
                with self.state:
                    self.state.volume_mouse_mode = 'lasso'
            entered, release = threading.Event(), threading.Event()
            def slow(*args, **kwargs):
                entered.set()
                if not release.wait(5):
                    raise RuntimeError('Worker timeout')
                return prepare_lasso_edit(*args, **kwargs)
            with patch('medical_viewer.controllers.volume.prepare_lasso_edit', side_effect=slow):
                token = self.controller.begin_lasso(192, 192)
                task = asyncio.create_task(self.controller.apply_lasso(token, LEFT))
                try:
                    self.assertTrue(await asyncio.to_thread(entered.wait, 2))
                    if action == 'reload':
                        self.controller.set_image(make_volume_image())
                    else:
                        self.controller.close()
                        self.viewer.close()
                finally:
                    release.set()
                    self.assertFalse(await task)
            self.assertIsNone(self.viewer.clipping.mask)
            self.assertFalse(self.state.clip_busy)

    async def test_late_worker_failure_cannot_change_new_dataset_or_gesture_state(self):
        entered, release = threading.Event(), threading.Event()
        def fail_late(*args, **kwargs):
            entered.set()
            if not release.wait(5):
                raise RuntimeError('Worker timeout')
            raise MemoryError()
        with patch('medical_viewer.controllers.volume.prepare_lasso_edit', side_effect=fail_late):
            token = self.controller.begin_lasso(192, 192)
            task = asyncio.create_task(self.controller.apply_lasso(token, LEFT))
            try:
                self.assertTrue(await asyncio.to_thread(entered.wait, 2))
                self.controller.set_image(make_volume_image())
                with self.state:
                    self.state.volume_mouse_mode = 'lasso'
                newer = self.controller.begin_lasso(192, 192)
            finally:
                release.set()
                self.assertFalse(await task)
        self.assertEqual(self.state.clip_error, '')
        self.assertTrue(self.state.clip_drawing)
        self.controller.cancel_lasso(newer)

    async def test_already_prepared_result_is_discarded_after_reload(self):
        entered, release = threading.Event(), threading.Event()
        def completed_then_wait(*args, **kwargs):
            edit = prepare_lasso_edit(*args, **kwargs)
            entered.set()
            if not release.wait(5):
                raise RuntimeError('Worker timeout')
            return edit
        with patch('medical_viewer.controllers.volume.prepare_lasso_edit', side_effect=completed_then_wait):
            token = self.controller.begin_lasso(192, 192)
            task = asyncio.create_task(self.controller.apply_lasso(token, LEFT))
            try:
                self.assertTrue(await asyncio.to_thread(entered.wait, 2))
                self.controller.set_image(make_volume_image())
            finally:
                release.set()
                self.assertFalse(await task)
        self.assertIsNone(self.viewer.clipping.mask)
        self.assertEqual(self.state.clip_undo_count, 0)

    def test_lasso_native_drag_does_not_rotate_camera_and_invalid_modes_are_rejected(self):
        camera = self.viewer.scene.renderer.GetActiveCamera()
        original = camera.GetPosition()
        self.viewer.scene.initialize()
        interactor = self.viewer.scene.interactor
        interactor.SetEventInformation(50, 50)
        interactor.LeftButtonPressEvent()
        interactor.SetEventInformation(100, 100)
        interactor.MouseMoveEvent()
        interactor.LeftButtonReleaseEvent()
        self.assertEqual(camera.GetPosition(), original)
        for mode in ('clip', 'invalid'):
            with self.state:
                self.state.volume_mouse_mode = mode
            self.assertEqual(self.state.volume_mouse_mode, 'lasso')
        self.state.dataset_busy = True
        self.assertIsNone(self.controller.begin_lasso(192, 192))
