"""Phase 1 journeys across the composed application, without patient data."""
import asyncio
import gc
from pathlib import Path
import tempfile
import unittest
import weakref
from unittest.mock import Mock
import numpy as np
from pydicom.uid import generate_uid
from trame_server.core import Server
from dicom_fixtures import write_slice
from medical_viewer.app import MedicalViewerApp
from medical_viewer.config import AppConfig

class Phase1IntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def test_six_techniques_reload_release_and_render_routing(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            uid=generate_uid()
            for k in range(4):
                write_slice(root,str(k),uid,position=(0,0,k),pixels=np.full((16,16),k*300,dtype=np.int16))
            app=MedicalViewerApp(AppConfig(data_dir=root),Server(client_type='vue3'))
            self.addCleanup(app.close)
            state=app.server.state
            state.ready()
            frames={name:Mock() for name in app.remote_views}
            for name, view in app.remote_views.items():
                view.update=frames[name]
            await app.dataset.scan_directory()
            await app.dataset.load_selected_series()
            with state:
                state.patient_browser_visible = False
            for mode in ('slice','full_mip','slab_mip','slice'):
                with state:
                    state.projection_mode=mode
                    state.window_level_preset='CTA'
                for v in app.mpr.viewers.values():
                    self.assertEqual(v.projection_mode,mode)
                    self.assertEqual(v.window_level,(700,200))
                    v.scene.render()
            for f in frames.values(): f.reset_mock()
            app.slice.set_window_level(710,210)
            frames['volume'].assert_not_called()
            app.slice.step_plane('axial',1)
            point=app.mpr.position_lps.copy()
            app.workspace.select_workspace('3d')
            with state:
                state.volume_mouse_mode = 'lasso'
            polygon = [[0, 0], [.5, 0], [.5, 1], [0, 1]]
            token = app.volume.begin_lasso(*app.volume_renderer.scene.render_window.GetSize())
            self.assertTrue(await app.volume.apply_lasso(token, polygon))
            for f in frames.values(): f.reset_mock()
            for mode in ('composite','mip'):
                with state:
                    state.volume_render_mode=mode
                app.volume_renderer.scene.render()
                self.assertIsNotNone(app.volume_renderer.mapper.GetMaskInput())
                self.assertEqual(app.volume_renderer.mapper.GetNumberOfClippingPlanes(),0)
                np.testing.assert_allclose(app.mpr.position_lps,point)
            for name in app.mpr.viewers: frames[name].assert_not_called()
            self.assertGreater(frames['volume'].call_count,0)
            for f in frames.values(): f.reset_mock()
            color=app.volume_renderer.property.GetRGBTransferFunction()
            app.volume.set_settings(*app.volume_renderer.settings)
            self.assertIs(color,app.volume_renderer.property.GetRGBTransferFunction())
            token = app.volume.begin_lasso(*app.volume_renderer.scene.render_window.GetSize())
            self.assertFalse(await app.volume.apply_lasso(token, polygon))
            for f in frames.values(): f.assert_not_called()
            old=weakref.ref(app.dataset.volume.data)
            await app.dataset.load_selected_series()
            for v in app.mpr.viewers.values(): v.scene.render()
            app.volume_renderer.scene.render()
            gc.collect()
            self.assertIsNone(old(), 'old HU buffer retained after replacement and pipeline update')
            self.assertEqual(state.clip_undo_count, 0)
            self.assertIsNone(app.volume_renderer.mapper.GetMaskInput())
            self.assertEqual(state.projection_mode,'slice')
            current=weakref.ref(app.dataset.volume.data)
            app.close()
            for _ in range(20):
                await asyncio.sleep(.01)  # Allow worker-future callbacks to release their result.
                gc.collect()
                if current() is None:
                    break
            self.assertIsNone(current(), 'closing app must release current HU buffer even while app remains referenced')

    async def test_close_while_worker_loads_cannot_retain_or_rebind_dataset(self):
        import threading
        from unittest.mock import patch
        from medical_viewer.core.dicom_loader import load_series
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);uid=generate_uid()
            for k in range(3):write_slice(root,str(k),uid,position=(0,0,k))
            app=MedicalViewerApp(AppConfig(data_dir=root),Server(client_type='vue3'))
            self.addCleanup(app.close)
            app.server.state.ready()
            await app.dataset.scan_directory()
            entered=threading.Event();release=threading.Event()
            def gated(series):
                entered.set()
                if not release.wait(5):raise RuntimeError('test worker timeout')
                return load_series(series)
            with patch('medical_viewer.controllers.dataset.load_series',gated):
                task=asyncio.create_task(app.dataset.load_selected_series())
                try:
                    self.assertTrue(await asyncio.to_thread(entered.wait,3))
                    app.close()
                finally:
                    release.set()
                    await task
            self.assertIsNone(app.dataset.volume)
            self.assertIsNone(app.volume_renderer.image_data)
