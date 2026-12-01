"""Dataset workflow through public callbacks and real synthetic DICOM files."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import gc
import weakref

import numpy as np

from pydicom.uid import generate_uid
from trame_server.core import Server
from vtkmodules.util.numpy_support import vtk_to_numpy

from dicom_fixtures import write_slice
from medical_viewer.config import AppConfig
from medical_viewer.controllers.dataset import DatasetController
from medical_viewer.ui.state import initialize_state
from medical_viewer.rendering.vtk_image import VtkConversionError


class DatasetWorkflowTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.uid = generate_uid()
        self.server = Server(name=generate_uid(), client_type="vue3")
        self.state = self.server.state
        initialize_state(self.state, AppConfig(data_dir=self.root))
        self.controller = DatasetController(self.state)
        self.addCleanup(self.controller.close)

    def write_pair(self, uid=None):
        uid = uid or self.uid
        for i in range(2):
            write_slice(self.root, f"{uid}-{i}.dcm", uid, position=(0, 0, i))

    async def test_scan_select_and_load_retains_voxels_only_on_python_side(self):
        self.write_pair()
        await self.controller.scan_directory()
        self.assertEqual(len(self.state.series_options), 1)
        self.assertEqual(self.state.selected_series_uid, self.uid)
        await self.controller.load_selected_series()
        self.assertEqual(self.controller.volume.data.shape, (2, 2, 3))
        self.assertEqual(self.state.volume_info["shape"], [2, 2, 3])
        self.assertEqual(self.state.volume_info["spacing"], [1, 2, 3])
        self.assertEqual(self.state.volume_info["hu_range"], [-1024, -1019])
        self.assertEqual(self.state.dataset_error, "")
        self.assertFalse(self.state.dataset_busy)
        self.assertNotIn("data", self.state.volume_info)

    async def test_multiple_series_require_explicit_choice(self):
        self.write_pair()
        other = generate_uid()
        self.write_pair(other)
        await self.controller.scan_directory()
        self.assertIsNone(self.state.selected_series_uid)
        await self.controller.load_selected_series()
        self.assertTrue(self.state.dataset_error)
        self.assertIsNone(self.controller.volume)
        self.state.selected_series_uid = other
        await self.controller.load_selected_series()
        self.assertEqual(self.controller.volume.series_uid, other)

    async def test_failed_load_preserves_previously_loaded_volume(self):
        self.write_pair()
        await self.controller.scan_directory()
        await self.controller.load_selected_series()
        original = self.controller.volume
        info = self.state.volume_info.copy()
        self.state.selected_series_uid = "not-a-series"
        await self.controller.load_selected_series()
        self.assertIs(self.controller.volume, original)
        self.assertEqual(self.state.volume_info, info)
        self.assertTrue(self.state.dataset_error)
        self.assertFalse(self.state.dataset_busy)

    async def test_changed_directory_requires_rescan(self):
        self.write_pair()
        await self.controller.scan_directory()
        self.state.dataset_directory = str(self.root / "other")
        await self.controller.load_selected_series()
        self.assertIsNone(self.controller.volume)
        self.assertTrue(self.state.dataset_error)
        self.assertFalse(self.state.dataset_busy)

    async def test_empty_scan_and_failure_clear_stale_selection(self):
        self.write_pair()
        await self.controller.scan_directory()
        self.state.dataset_directory = str(self.root / "missing")
        await self.controller.scan_directory()
        self.assertEqual(self.state.series_options, [])
        self.assertIsNone(self.state.selected_series_uid)
        self.assertTrue(self.state.dataset_error)
        self.state.dataset_directory = " "
        await self.controller.scan_directory()
        self.assertTrue(self.state.dataset_error)

    async def test_scan_reports_rejected_files(self):
        self.write_pair()
        write_slice(self.root, "bad.dcm", self.uid, SeriesInstanceUID=None)
        (self.root / "note.txt").write_text("not dicom")
        await self.controller.scan_directory()
        self.assertIn("1", self.state.scan_warning)
        self.assertEqual(self.state.scan_info["invalid_headers"], 1)
        self.assertEqual(self.state.scan_info["non_dicom_files"], 1)

    async def test_out_of_memory_reports_error_and_preserves_volume(self):
        self.write_pair()
        await self.controller.scan_directory()
        await self.controller.load_selected_series()
        original = self.controller.volume
        with patch("medical_viewer.controllers.dataset.load_series", side_effect=MemoryError):
            await self.controller.load_selected_series()
        self.assertIs(self.controller.volume, original)
        self.assertTrue(self.state.dataset_error)
        self.assertFalse(self.state.dataset_busy)

    async def test_busy_workflow_rejects_overlapping_actions(self):
        self.write_pair()
        self.state.dataset_busy = True
        await self.controller.scan_directory()
        await self.controller.load_selected_series()
        self.assertIsNone(self.controller.volume)
        self.assertEqual(self.state.series_options, [])

    async def test_series_with_identical_descriptions_have_distinct_labels(self):
        self.write_pair()
        self.write_pair(generate_uid())
        await self.controller.scan_directory()
        labels = [option["title"] for option in self.state.series_options]
        self.assertEqual(len(set(labels)), 2)

    async def test_loaded_dataset_shares_one_vtk_image_without_copying_voxels(self):
        self.write_pair()
        self.assertIsNone(self.controller.vtk_image)
        await self.controller.scan_directory()
        await self.controller.load_selected_series()
        first_viewer_input = self.controller.vtk_image
        second_viewer_input = self.controller.vtk_image
        self.assertIs(first_viewer_input, second_viewer_input)
        self.assertEqual(first_viewer_input.GetDimensions(), (3, 2, 2))
        self.assertTrue(np.shares_memory(
            vtk_to_numpy(first_viewer_input.GetPointData().GetScalars()), self.controller.volume.data,
        ))
        self.assertEqual(self.state.volume_info["vtk_dimensions"], [3, 2, 2])
        self.assertNotIn("vtk_image", self.state.to_dict())

    async def test_vtk_conversion_failure_preserves_volume_image_and_metadata(self):
        self.write_pair()
        await self.controller.scan_directory()
        await self.controller.load_selected_series()
        original_volume, original_image = self.controller.volume, self.controller.vtk_image
        original_info = self.state.volume_info.copy()
        with patch("medical_viewer.controllers.dataset.VtkImage", side_effect=VtkConversionError("Invalid geometry")):
            await self.controller.load_selected_series()
        self.assertIs(self.controller.volume, original_volume)
        self.assertIs(self.controller.vtk_image, original_image)
        self.assertEqual(self.state.volume_info, original_info)
        self.assertIn("Invalid geometry", self.state.dataset_error)
        self.assertFalse(self.state.dataset_busy)

    async def test_new_dataset_replaces_volume_and_image_together_and_old_input_stays_valid(self):
        self.write_pair()
        await self.controller.scan_directory()
        await self.controller.load_selected_series()
        old_image = self.controller.vtk_image
        old_buffer = weakref.ref(self.controller.volume.data)
        other = generate_uid()
        self.write_pair(other)
        await self.controller.scan_directory()
        self.state.selected_series_uid = other
        await self.controller.load_selected_series()
        gc.collect()
        self.assertEqual(self.controller.volume.series_uid, other)
        self.assertIsNot(self.controller.vtk_image, old_image)
        self.assertIsNotNone(old_buffer())
        self.assertEqual(old_image.GetScalarComponentAsFloat(0, 0, 0, 0), -1024)
        self.assertFalse(np.shares_memory(old_buffer(), self.controller.volume.data))

    async def test_vtk_allocation_failure_preserves_current_dataset(self):
        self.write_pair()
        await self.controller.scan_directory()
        await self.controller.load_selected_series()
        original_volume, original_image = self.controller.volume, self.controller.vtk_image
        with patch("medical_viewer.controllers.dataset.VtkImage", side_effect=MemoryError):
            await self.controller.load_selected_series()
        self.assertIs(self.controller.volume, original_volume)
        self.assertIs(self.controller.vtk_image, original_image)
        self.assertTrue(self.state.dataset_error)
        self.assertFalse(self.state.dataset_busy)

    async def test_successful_load_notifies_viewer_even_when_metadata_is_unchanged(self):
        received = []
        controller = DatasetController(self.state, on_loaded=received.append)
        self.write_pair()
        await controller.scan_directory()
        await controller.load_selected_series()
        self.assertIs(received[0], controller.vtk_image)
        await controller.load_selected_series()
        self.assertEqual(len(received), 2)
        self.assertIs(received[1], controller.vtk_image)
        self.assertIsNot(received[0], received[1])
