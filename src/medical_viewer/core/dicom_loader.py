"""Discover series and load regular, single-frame CT stacks as HU volumes."""

from dataclasses import dataclass
import os
from pathlib import Path

import numpy as np
import pydicom
from pydicom.errors import InvalidDicomError
from pydicom.pixels import apply_rescale
from pydicom.uid import CTImageStorage

from medical_viewer.core.errors import (
    DicomReadError, DicomValidationError, PixelDecodingError, SeriesSelectionError,
)
from medical_viewer.core.geometry import ORIENTATION_ATOL, geometry_from_slices
from medical_viewer.core.volume import Volume


@dataclass(frozen=True)
class DicomSeries:
    uid: str
    modality: str
    description: str
    files: tuple[Path, ...]

    @property
    def instance_count(self) -> int:
        return len(self.files)


@dataclass(frozen=True)
class ScanIssue:
    path: Path
    message: str


@dataclass(frozen=True)
class ScanResult:
    series: tuple[DicomSeries, ...]
    skipped_files: tuple[Path, ...] = ()
    issues: tuple[ScanIssue, ...] = ()


def scan_series(directory: str | Path) -> ScanResult:
    """Read Part 10 headers recursively, regardless of filename extension.

    Pixel data is not decoded here. Non-DICOM files and invalid headers are
    reported separately so a partial scan cannot look like a complete one.
    """
    directory = Path(directory).expanduser().resolve()
    if not directory.is_dir():
        raise DicomReadError(f"Dataset directory does not exist: {directory}")
    groups = {}
    skipped = []
    issues = []

    def walk_error(error):
        raise DicomReadError(f"Cannot scan dataset directory: {error}") from error

    for current, folders, filenames in os.walk(directory, onerror=walk_error):
        folders.sort()
        for name in sorted(filenames):
            path = Path(current) / name
            try:
                ds = pydicom.dcmread(path, stop_before_pixels=True, specific_tags=[
                    "SeriesInstanceUID", "Modality", "SeriesDescription",
                ])
            except InvalidDicomError:
                skipped.append(path)
                continue
            except (OSError, ValueError, EOFError) as error:
                issues.append(ScanIssue(path, f"Cannot read DICOM header: {error}"))
                continue
            uid = str(ds.get("SeriesInstanceUID", "")).strip()
            if not uid:
                issues.append(ScanIssue(path, "Missing SeriesInstanceUID"))
                continue
            if uid not in groups:
                groups[uid] = (str(ds.get("Modality", "")), str(ds.get("SeriesDescription", "")), [])
            groups[uid][2].append(path)

    return ScanResult(
        series=tuple(DicomSeries(uid, *groups[uid][:2], tuple(groups[uid][2])) for uid in sorted(groups)),
        skipped_files=tuple(skipped),
        issues=tuple(issues),
    )


def select_series(result: ScanResult, series_uid: str | None = None) -> DicomSeries:
    """Select a UID, or the sole series; multiple series require a choice."""
    if series_uid is not None:
        for series in result.series:
            if series.uid == series_uid:
                return series
        raise SeriesSelectionError("The selected SeriesInstanceUID was not found")
    if not result.series:
        raise SeriesSelectionError("No DICOM series found")
    if len(result.series) != 1:
        raise SeriesSelectionError("Multiple DICOM series found; select a SeriesInstanceUID")
    return result.series[0]


def _required(ds, name):
    value = ds.get(name)
    if value is None or str(value).strip() == "":
        raise DicomValidationError(f"Missing {name}")
    return value


def _numbers(ds, name, length):
    values = np.asarray(_required(ds, name), dtype=float)
    if values.shape != (length,) or not np.isfinite(values).all():
        raise DicomValidationError(f"Invalid {name}")
    return values


def _validate_header(ds):
    if ds.get("Modality") != "CT" or ds.get("SOPClassUID") != CTImageStorage:
        raise DicomValidationError("M01 supports classic CT Image Storage only")
    if int(ds.get("NumberOfFrames", 1)) != 1:
        raise DicomValidationError("Multi-frame CT is not supported by M01")
    for key in ("SOPInstanceUID", "StudyInstanceUID", "SeriesInstanceUID", "FrameOfReferenceUID"):
        _required(ds, key)
    if int(_required(ds, "Rows")) <= 0 or int(_required(ds, "Columns")) <= 0:
        raise DicomValidationError("Rows and Columns must be positive")
    if ds.get("SamplesPerPixel") != 1 or ds.get("PhotometricInterpretation") not in ("MONOCHROME1", "MONOCHROME2"):
        raise DicomValidationError("Only monochrome CT pixels are supported")
    if ds.get("BitsAllocated") != 16 or ds.get("PixelRepresentation") not in (0, 1):
        raise DicomValidationError("CT requires 16-bit signed or unsigned pixel storage")
    bits_stored = int(_required(ds, "BitsStored"))
    if not 1 <= bits_stored <= 16 or ds.get("HighBit") != bits_stored - 1:
        raise DicomValidationError("Invalid BitsStored or HighBit")

    _numbers(ds, "ImagePositionPatient", 3)
    _numbers(ds, "ImageOrientationPatient", 6)
    if np.any(_numbers(ds, "PixelSpacing", 2) <= 0):
        raise DicomValidationError("PixelSpacing must be positive")
    slope = float(_required(ds, "RescaleSlope"))
    intercept = float(_required(ds, "RescaleIntercept"))
    if not np.isfinite([slope, intercept]).all() or slope == 0:
        raise DicomValidationError("Invalid RescaleSlope or RescaleIntercept")
    if "ModalityLUTSequence" in ds:
        raise DicomValidationError("Modality LUT sequences are not supported by M01")
    image_type = ds.get("ImageType", [])
    if "LOCALIZER" in image_type:
        raise DicomValidationError("Localizer images cannot form a CT volume")
    rescale_type = ds.get("RescaleType")
    implicit_hu = (
        len(image_type) >= 3 and image_type[0] == "ORIGINAL"
        and image_type[2] != "LOCALIZER" and ds.get("MultienergyCTAcquisition", "NO") == "NO"
    )
    if rescale_type != "HU" and not (rescale_type is None and implicit_hu):
        raise DicomValidationError("CT rescale output units must be HU")


def load_series(series: DicomSeries) -> Volume:
    """Validate every header before allocating/decoding a spatial HU stack."""
    if len(series.files) < 2:
        raise DicomValidationError("A volume requires at least two CT slices")
    headers = []
    seen_instances = set()
    for path in series.files:
        try:
            ds = pydicom.dcmread(path, stop_before_pixels=True)
        except (OSError, InvalidDicomError, ValueError, EOFError) as error:
            raise DicomReadError(f"Cannot read DICOM file: {path}") from error
        try:
            _validate_header(ds)
        except (TypeError, ValueError, OverflowError) as error:
            raise DicomValidationError(f"Invalid numeric DICOM metadata in {path.name}") from error
        if ds.SeriesInstanceUID != series.uid:
            raise DicomValidationError("File does not belong to the selected series")
        if ds.SOPInstanceUID in seen_instances:
            raise DicomValidationError("Series contains duplicate SOPInstanceUID values")
        seen_instances.add(ds.SOPInstanceUID)
        headers.append(ds)

    first = headers[0]
    consistent_fields = (
        "StudyInstanceUID", "FrameOfReferenceUID", "Rows", "Columns", "SamplesPerPixel",
        "PhotometricInterpretation", "BitsAllocated", "BitsStored", "HighBit", "PixelRepresentation",
    )
    for ds in headers[1:]:
        for key in consistent_fields:
            if ds.get(key) != first.get(key):
                raise DicomValidationError(f"Inconsistent {key} within the series")
        if not np.allclose(ds.ImageOrientationPatient, first.ImageOrientationPatient, atol=ORIENTATION_ATOL, rtol=0):
            raise DicomValidationError("Inconsistent ImageOrientationPatient within the series")
        if not np.allclose(ds.PixelSpacing, first.PixelSpacing, atol=1e-6, rtol=1e-5):
            raise DicomValidationError("Inconsistent PixelSpacing within the series")

    geometry, order = geometry_from_slices(
        [ds.ImagePositionPatient for ds in headers], first.ImageOrientationPatient, first.PixelSpacing,
    )
    data = np.empty((len(headers), int(first.Rows), int(first.Columns)), dtype=np.float32)
    ordered_files = tuple(series.files[int(i)] for i in order)
    for k, index in enumerate(order):
        path = series.files[int(index)]
        try:
            ds = pydicom.dcmread(path)
            pixels = ds.pixel_array
            if pixels.shape != data.shape[1:]:
                raise ValueError("Decoded pixel dimensions do not match the validated header")
            with np.errstate(over="ignore", invalid="ignore"):
                data[k] = apply_rescale(pixels, headers[int(index)])
        except (OSError, AttributeError, TypeError, ValueError, RuntimeError, NotImplementedError) as error:
            raise PixelDecodingError(
                f"Cannot decode pixels in {path.name}; verify pixel data and the decoder for "
                f"TransferSyntaxUID {headers[int(index)].file_meta.get('TransferSyntaxUID', 'missing')}: {error}"
            ) from error
        if not np.isfinite(data[k]).all():
            raise DicomValidationError("Rescaled HU values exceed the finite float32 range")

    return Volume(
        data=data, geometry=geometry, series_uid=series.uid,
        frame_of_reference_uid=str(first.FrameOfReferenceUID), source_files=ordered_files,
    )
