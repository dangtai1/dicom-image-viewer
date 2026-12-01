"""Patient folders are listed first and opened through a single public action."""

import asyncio
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from pydicom.uid import generate_uid
from trame_server.core import Server

from dicom_fixtures import write_slice
from medical_viewer.config import AppConfig
from medical_viewer.controllers.dataset import DatasetController
from medical_viewer.core.dicom_loader import scan_series
from medical_viewer.ui.state import initialize_state


class PatientLibraryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name) / "data"
        self.root.mkdir()
        self.server = Server(name=generate_uid(), client_type="vue3")
        self.state = self.server.state
        initialize_state(self.state, AppConfig(data_dir=self.root))

    def controller(self):
        controller = DatasetController(self.state)
        self.addCleanup(controller.close)
        return controller

    def patient(self, patient_id, count=3, uid=None, **metadata):
        folder = self.root / patient_id / "study" / "series"
        folder.mkdir(parents=True, exist_ok=True)
        uid = uid or generate_uid()
        for i in range(count):
            write_slice(folder, f"{uid}-{i}", uid, position=(0, 0, i), **metadata)
        return uid

    def test_startup_lists_only_immediate_patient_folders_without_scanning_images(self):
        self.patient("patient-b")
        self.patient("patient-a")
        (self.root / "notes.txt").write_text("ignored")
        (self.root / "external").symlink_to(self.root.parent, target_is_directory=True)
        with patch("medical_viewer.controllers.dataset.scan_series", side_effect=AssertionError("scanned at startup")):
            controller = self.controller()
        self.assertEqual(self.state.patient_ids, ["patient-a", "patient-b"])
        self.assertTrue(self.state.patient_browser_visible)
        self.assertIsNone(controller.volume)
        self.assertEqual(self.state.series_options, [])

    async def test_open_patient_scans_nested_images_loads_and_enters_viewer(self):
        uid = self.patient("patient-a")
        controller = self.controller()
        await controller.open_patient("patient-a")
        self.assertEqual(controller.volume.series_uid, uid)
        self.assertEqual(controller.volume.data.shape, (3, 2, 3))
        self.assertEqual(self.state.loaded_patient_id, "patient-a")
        self.assertEqual(self.state.selected_patient_id, "patient-a")
        self.assertFalse(self.state.patient_browser_visible)
        self.assertFalse(self.state.dataset_busy)
        self.assertEqual(self.state.dataset_error, "")

    async def test_return_to_list_refreshes_and_opening_another_patient_replaces_volume(self):
        self.patient("patient-a")
        controller = self.controller()
        await controller.open_patient("patient-a")
        first = controller.volume
        uid = self.patient("patient-b", count=4)
        controller.show_patient_browser()
        self.assertTrue(self.state.patient_browser_visible)
        self.assertEqual(self.state.patient_ids, ["patient-a", "patient-b"])
        await controller.open_patient("patient-b")
        self.assertEqual(controller.volume.series_uid, uid)
        self.assertIsNot(controller.volume, first)
        self.assertEqual(self.state.loaded_patient_id, "patient-b")
        self.assertFalse(self.state.patient_browser_visible)

    async def test_multiple_series_auto_selects_largest_ct_without_mixing_series(self):
        self.patient("patient-a", count=2)
        largest = self.patient("patient-a", count=4)
        self.patient("patient-a", count=6, Modality="MR")
        controller = self.controller()
        await controller.open_patient("patient-a")
        self.assertEqual(controller.volume.series_uid, largest)
        self.assertEqual(controller.volume.data.shape[0], 4)
        self.assertEqual(len(self.state.series_options), 3)

    async def test_invalid_or_removed_patient_stays_in_list_and_preserves_loaded_volume(self):
        self.patient("patient-a")
        controller = self.controller()
        await controller.open_patient("patient-a")
        original = controller.volume
        controller.show_patient_browser()
        (self.root / "empty").mkdir()
        controller.refresh_patients()
        (self.root / "empty").rmdir()
        for patient_id in ("../patient-a", str(self.root / "patient-a"), "unknown", "empty"):
            await controller.open_patient(patient_id)
            self.assertTrue(self.state.dataset_error)
            self.assertTrue(self.state.patient_browser_visible)
            self.assertIs(controller.volume, original)
            self.assertEqual(self.state.loaded_patient_id, "patient-a")
            self.assertFalse(self.state.dataset_busy)

    async def test_empty_or_unsupported_patient_reports_error_without_opening_viewer(self):
        (self.root / "empty").mkdir()
        self.patient("mr-only", Modality="MR")
        self.patient("invalid-ct", RescaleType="OD")
        controller = self.controller()
        for patient_id in ("empty", "mr-only", "invalid-ct"):
            await controller.open_patient(patient_id)
            self.assertTrue(self.state.dataset_error)
            self.assertTrue(self.state.patient_browser_visible)
            self.assertIsNone(controller.volume)
            self.assertEqual(self.state.loaded_patient_id, "")

    def test_missing_root_is_an_empty_list_and_can_be_refreshed(self):
        self.root.rmdir()
        controller = self.controller()
        self.assertEqual(self.state.patient_ids, [])
        self.assertEqual(self.state.patient_list_error, "")
        self.patient("new-patient")
        controller.refresh_patients()
        self.assertEqual(self.state.patient_ids, ["new-patient"])

    async def test_busy_and_closed_controller_ignore_open_and_navigation(self):
        self.patient("patient-a")
        controller = self.controller()
        self.state.patient_browser_visible = False
        self.state.dataset_busy = True
        await controller.open_patient("patient-a")
        controller.show_patient_browser()
        self.assertIsNone(controller.volume)
        self.assertFalse(self.state.patient_browser_visible)
        self.state.dataset_busy = False
        controller.close()
        await controller.open_patient("patient-a")
        controller.show_patient_browser()
        self.assertIsNone(controller.volume)
        self.assertFalse(self.state.patient_browser_visible)

    async def test_double_open_while_scan_runs_loads_only_the_first_patient(self):
        first_uid = self.patient("patient-a")
        self.patient("patient-b")
        controller = self.controller()
        entered = asyncio.Event()
        release = asyncio.Event()

        async def delayed_scan(function, *args):
            if function is scan_series:
                entered.set()
                await release.wait()
            return function(*args)

        with patch("medical_viewer.controllers.dataset.asyncio.to_thread", side_effect=delayed_scan):
            first = asyncio.create_task(controller.open_patient("patient-a"))
            await entered.wait()
            await controller.open_patient("patient-b")
            release.set()
            await first
        self.assertEqual(controller.volume.series_uid, first_uid)
        self.assertEqual(self.state.loaded_patient_id, "patient-a")
