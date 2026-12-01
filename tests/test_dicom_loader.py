"""DICOM discovery and reconstruction through the loader's public API."""

from pathlib import Path
import json
import subprocess
import sys
import tempfile
import unittest

import numpy as np
from pydicom import dcmread
from pydicom.uid import MRImageStorage, RLELossless, generate_uid

from dicom_fixtures import write_slice
from medical_viewer.core.dicom_loader import load_series, scan_series, select_series
from medical_viewer.core.errors import (
    DicomReadError, DicomValidationError, PixelDecodingError, SeriesSelectionError,
)


class DicomLoaderTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.uid = generate_uid()

    def pair(self, **second_overrides):
        first = write_slice(self.root, "first", self.uid)
        second = write_slice(
            self.root, "second.dcm", self.uid,
            position=(10, 20, 0.625), **second_overrides,
        )
        return first, second

    def load(self):
        return load_series(select_series(scan_series(self.root), self.uid))

    def test_recursive_scan_groups_series_and_reports_non_dicom(self):
        self.pair()
        other = generate_uid()
        write_slice(self.root / "nested", "image.bin", other)
        (self.root / "notes.txt").write_text("not DICOM")
        result = scan_series(self.root)

        self.assertEqual({s.uid: s.instance_count for s in result.series}, {self.uid: 2, other: 1})
        self.assertEqual(len(result.skipped_files), 1)
        self.assertEqual(result.issues, ())
        with self.assertRaises(SeriesSelectionError):
            select_series(result)
        self.assertEqual(select_series(result, self.uid).uid, self.uid)
        with self.assertRaises(SeriesSelectionError):
            select_series(result, generate_uid())

    def test_empty_or_missing_directory_has_explicit_outcome(self):
        self.assertEqual(scan_series(self.root).series, ())
        with self.assertRaises(SeriesSelectionError):
            select_series(scan_series(self.root))
        with self.assertRaises(DicomReadError):
            scan_series(self.root / "missing")

    def test_missing_series_uid_is_reported_as_scan_issue(self):
        write_slice(self.root, "bad.dcm", self.uid, SeriesInstanceUID=None)
        result = scan_series(self.root)
        self.assertEqual(result.series, ())
        self.assertEqual(len(result.issues), 1)
        self.assertIn("SeriesInstanceUID", result.issues[0].message)

    def test_spatial_order_hu_and_geometry_ignore_filenames_and_instance_numbers(self):
        write_slice(self.root, "a.dcm", self.uid, position=(10, 20, 5),
                    pixels=[[10, 20, 30], [40, 50, 60]], RescaleSlope=0.5, RescaleIntercept=-100, InstanceNumber=1)
        write_slice(self.root, "z.dcm", self.uid, position=(10, 20, 3),
                    pixels=[[-10, 0, 10], [20, 30, 40]], RescaleSlope=2, RescaleIntercept=-1000, InstanceNumber=99)
        volume = self.load()

        self.assertEqual(volume.data.shape, (2, 2, 3))
        self.assertEqual(volume.data.dtype, np.float32)
        np.testing.assert_array_equal(volume.data[0], [[-1020, -1000, -980], [-960, -940, -920]])
        np.testing.assert_array_equal(volume.data[1], [[-95, -90, -85], [-80, -75, -70]])
        self.assertEqual(volume.geometry.spacing, (2, 2, 3))
        self.assertEqual(volume.geometry.origin, (10, 20, 3))
        np.testing.assert_allclose(volume.geometry.voxel_to_patient((1, 1, 2)), (16, 22, 5))
        self.assertEqual([p.name for p in volume.source_files], ["z.dcm", "a.dcm"])
        self.assertEqual(volume.series_uid, self.uid)
        self.assertEqual(volume.units, "HU")

    def test_unsigned_pixels_do_not_overflow_and_monochrome1_does_not_invert_hu(self):
        for i in range(2):
            write_slice(self.root, str(i), self.uid, position=(0, 0, i),
                        pixels=np.array([[0, 40000, 65535]], dtype=np.uint16),
                        PhotometricInterpretation="MONOCHROME1", RescaleSlope=0.25, RescaleIntercept=-1000)
        np.testing.assert_array_equal(self.load().data[0], [[-1000, 9000, 15383.75]])

    def test_rle_compressed_pixels_are_decoded(self):
        paths = self.pair()
        for path in paths:
            ds = dcmread(path)
            ds.compress(RLELossless)
            ds.save_as(path, enforce_file_format=True)
        np.testing.assert_array_equal(self.load().data[0], [[-1024, -1023, -1022], [-1021, -1020, -1019]])

    def test_corrupt_pixels_raise_decode_error_without_dropping_slice(self):
        self.pair(PixelData=b"\0\0")
        with self.assertRaises(PixelDecodingError):
            self.load()

    def test_rejects_single_slice(self):
        write_slice(self.root, "only.dcm", self.uid)
        with self.assertRaisesRegex(DicomValidationError, "two"):
            self.load()

    def test_rejects_inconsistent_or_unsupported_headers(self):
        cases = [
            {"Rows": 3}, {"Columns": 4}, {"PixelSpacing": [2, 4]},
            {"PixelSpacing": [0, 3]}, {"PixelSpacing": [2, float("nan")]},
            {"ImageOrientationPatient": [0, 1, 0, 1, 0, 0]},
            {"ImageOrientationPatient": [1, 0, 0, 1, 0, 0]},
            {"ImageOrientationPatient": None}, {"ImagePositionPatient": None},
            {"ImagePositionPatient": [0, 0, float("nan")]},
            {"FrameOfReferenceUID": generate_uid()}, {"StudyInstanceUID": generate_uid()},
            {"Modality": "MR", "SOPClassUID": MRImageStorage},
            {"NumberOfFrames": 2}, {"SamplesPerPixel": 3},
            {"PhotometricInterpretation": "RGB"}, {"PixelRepresentation": 2},
            {"BitsStored": 17}, {"HighBit": 9},
            {"RescaleSlope": None}, {"RescaleIntercept": None},
            {"RescaleSlope": 0}, {"RescaleSlope": float("nan")},
            {"RescaleIntercept": float("inf")}, {"RescaleType": "US"},
            {"ImageType": ["ORIGINAL", "PRIMARY", "LOCALIZER"]},
        ]
        for changes in cases:
            with self.subTest(changes=changes), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                write_slice(root, "a", self.uid)
                write_slice(root, "b", self.uid, position=(10, 20, 1), **changes)
                with self.assertRaises(DicomValidationError):
                    load_series(select_series(scan_series(root)))

    def test_rejects_duplicate_instance_uid(self):
        first, second = self.pair()
        ds = dcmread(second)
        ds.SOPInstanceUID = dcmread(first).SOPInstanceUID
        ds.save_as(second, enforce_file_format=True)
        with self.assertRaisesRegex(DicomValidationError, "duplicate"):
            self.load()

    def test_implicit_hu_is_allowed_only_for_original_nonlocalizer_single_energy_ct(self):
        self.pair(RescaleType=None)
        self.assertEqual(self.load().units, "HU")
        for changes in (
            {"RescaleType": None, "ImageType": ["DERIVED", "PRIMARY", "AXIAL"]},
            {"RescaleType": None, "MultienergyCTAcquisition": "YES"},
            {"RescaleType": None, "ImageType": None},
        ):
            with self.subTest(changes=changes):
                write_slice(self.root, "second.dcm", self.uid, position=(10, 20, 1), **changes)
                with self.assertRaises(DicomValidationError):
                    self.load()

    def test_negative_rescale_slope_and_12bit_signed_pixels(self):
        for i in range(2):
            write_slice(self.root, str(i), self.uid, position=(0, 0, i),
                        pixels=[[-2048, -1, 2047]], BitsStored=12, HighBit=11,
                        RescaleSlope=-0.5, RescaleIntercept=10)
        np.testing.assert_array_equal(self.load().data[0], [[1034, 10.5, -1013.5]])

    def test_selecting_one_series_does_not_mix_other_series_pixels(self):
        self.pair()
        other = generate_uid()
        for i in range(2):
            write_slice(self.root, f"other-{i}", other, position=(0, 0, i),
                        pixels=[[20, 30]], RescaleIntercept=0)
        volume = load_series(select_series(scan_series(self.root), other))
        np.testing.assert_array_equal(volume.data, [[[20, 30]], [[20, 30]]])
        self.assertEqual(volume.series_uid, other)

    def test_files_removed_after_discovery_are_reported(self):
        first, _ = self.pair()
        series = select_series(scan_series(self.root))
        first.unlink()
        with self.assertRaises(DicomReadError):
            load_series(series)

    def test_hu_overflow_is_rejected(self):
        self.pair(RescaleSlope=1e40)
        with self.assertRaises(DicomValidationError):
            self.load()

    def test_inspect_command_reports_reconstructed_output(self):
        self.pair()
        script = Path(__file__).resolve().parents[1] / "scripts" / "inspect_dicom.py"
        result = subprocess.run(
            [sys.executable, str(script), str(self.root), "--load", "--series-uid", self.uid],
            capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        summary = json.loads(result.stdout)
        self.assertEqual(summary["volume"]["shape_zyx"], [2, 2, 3])
        self.assertEqual(summary["volume"]["spacing_zyx_mm"], [0.625, 2, 3])
        self.assertEqual(summary["volume"]["hu_range"], [-1024, -1019])


if __name__ == "__main__":
    unittest.main()
