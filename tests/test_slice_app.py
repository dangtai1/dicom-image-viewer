"""Actual application wiring from a DICOM selection into the remote view."""

from pathlib import Path
import tempfile
import unittest

from pydicom.uid import generate_uid
from trame_server.core import Server

from dicom_fixtures import write_slice
from medical_viewer.app import MedicalViewerApp
from medical_viewer.config import AppConfig


class SliceApplicationTests(unittest.IsolatedAsyncioTestCase):
    async def test_patient_landing_page_opens_images_in_all_viewers(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            patient_id = "patient-001"
            uid = generate_uid()
            for i in range(3):
                write_slice(root / patient_id / "study", str(i), uid, position=(0, 0, i))
            app = MedicalViewerApp(AppConfig(data_dir=root), Server(client_type="vue3"))
            self.addCleanup(app.close)
            app.server.state.ready()
            self.assertEqual(app.server.state.patient_ids, [patient_id])
            self.assertTrue(app.server.state.patient_browser_visible)
            self.assertIsNone(app.dataset.volume)
            await app.dataset.open_patient(patient_id)
            self.assertFalse(app.server.state.patient_browser_visible)
            for viewer in app.mpr.viewers.values():
                self.assertIs(viewer.mapper.GetInput(), app.dataset.vtk_image)
            self.assertIs(app.volume_renderer.mapper.GetInput(), app.dataset.vtk_image)
            self.assertEqual(app.dataset.volume.series_uid, uid)

    async def test_loading_and_reloading_bind_current_shared_image_to_slice_pipeline(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            uid = generate_uid()
            for i in range(3):
                write_slice(root, str(i), uid, position=(0, 0, i))
            app = MedicalViewerApp(AppConfig(data_dir=root), Server(client_type="vue3"))
            self.addCleanup(app.close)
            app.server.state.ready()
            await app.dataset.scan_directory()
            await app.dataset.load_selected_series()
            self.assertIs(app.slice_viewer.mapper.GetInput(), app.dataset.vtk_image)
            for viewer in app.mpr.viewers.values():
                self.assertIs(viewer.mapper.GetInput(), app.dataset.vtk_image)
            self.assertEqual(set(app.remote_views), {"axial", "coronal", "sagittal", "volume"})
            self.assertIs(app.volume_renderer.mapper.GetInput(), app.dataset.vtk_image)
            self.assertTrue(app.server.state.volume_ready)
            self.assertEqual(app.server.state.slice_index, 1)
            with app.server.state:
                app.server.state.window_level_preset = "Brain"
            self.assertEqual(app.slice_viewer.window_level, (80, 40))
            app.scene.initialize()
            app.server.state.slice_mouse_mode = "window_level"
            interactor = app.scene.interactor
            interactor.SetEventInformation(128, 128)
            interactor.LeftButtonPressEvent()
            interactor.SetEventInformation(138, 138)
            interactor.MouseMoveEvent()
            interactor.LeftButtonReleaseEvent()
            self.assertEqual(app.slice_viewer.window_level, (120, 60))
            for viewer in app.mpr.viewers.values():
                self.assertEqual(viewer.window_level, (120, 60))
            self.assertEqual((app.server.state.window_width, app.server.state.window_level), (120, 60))
            with app.server.state:
                app.server.state.projection_mode = "slab_mip"
                app.server.state.slab_thickness_mm = 4.5
            for viewer in app.mpr.viewers.values():
                self.assertEqual((viewer.projection_mode, viewer.mapper.GetSlabThickness()), ("slab_mip", 4.5))
            with app.server.state:
                app.server.state.projection_mode = "full_mip"
            for viewer in app.mpr.viewers.values():
                bounds = app.dataset.vtk_image.GetBounds()
                self.assertEqual(viewer.projection_mode, "full_mip")
                self.assertAlmostEqual(viewer.mapper.GetSlabThickness(), bounds[2 * viewer.axis + 1] - bounds[2 * viewer.axis])
            with app.server.state:
                app.server.state.volume_preset = "CTA"
            with app.server.state:
                app.server.state.volume_opacity = .4
                app.server.state.volume_render_mode = "mip"
            self.assertEqual(app.volume_renderer.settings, ("mip", .4, 1., 1., 1., True))
            self.assertEqual(app.server.state.projection_mode, "full_mip")
            self.assertEqual((app.server.state.window_width, app.server.state.window_level), (120, 60))
            previous = app.slice_viewer.mapper.GetInput()
            await app.dataset.load_selected_series()
            self.assertIsNot(app.slice_viewer.mapper.GetInput(), previous)
            self.assertIs(app.slice_viewer.mapper.GetInput(), app.dataset.vtk_image)
            for viewer in app.mpr.viewers.values():
                self.assertIs(viewer.mapper.GetInput(), app.dataset.vtk_image)
            self.assertIs(app.volume_renderer.mapper.GetInput(), app.dataset.vtk_image)
            self.assertIsNot(app.volume_renderer.mapper.GetInput(), previous)
            self.assertEqual((app.server.state.volume_preset, app.server.state.volume_opacity,
                              app.server.state.volume_render_mode), ("Bone", 1., "composite"))
            self.assertEqual(app.slice_viewer.window_level, (400, 40))
            self.assertEqual(app.server.state.window_level_preset, "Soft Tissue")
            self.assertEqual(app.server.state.projection_mode, "slice")
            self.assertEqual(app.server.state.slab_thickness_mm, min(10, app.server.state.slab_max_mm))
            previous = app.dataset.vtk_image
            app.server.state.dataset_directory = str(root / "missing")
            await app.dataset.load_selected_series()
            self.assertTrue(app.server.state.dataset_error)
            self.assertIs(app.volume_renderer.mapper.GetInput(), previous)
