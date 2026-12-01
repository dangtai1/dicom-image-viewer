"""Small anonymous CT files; no local patient data is used by tests."""

from pathlib import Path

import numpy as np
from pydicom import dcmwrite
from pydicom.dataset import FileDataset, FileMetaDataset
from pydicom.uid import CTImageStorage, ExplicitVRLittleEndian, generate_uid

STUDY_UID = generate_uid()
FRAME_UID = generate_uid()


def write_slice(
    directory: Path,
    name: str,
    series_uid: str,
    position=(10.0, 20.0, 0.0),
    pixels=None,
    orientation=(1, 0, 0, 0, 1, 0),
    spacing=(2.0, 3.0),
    **overrides,
) -> Path:
    path = directory / name
    path.parent.mkdir(parents=True, exist_ok=True)
    pixels = np.asarray(pixels if pixels is not None else [[0, 1, 2], [3, 4, 5]])
    unsigned = pixels.dtype.kind == "u"
    pixels = pixels.astype("<u2" if unsigned else "<i2")
    sop_uid = generate_uid()
    meta = FileMetaDataset()
    meta.MediaStorageSOPClassUID = CTImageStorage
    meta.MediaStorageSOPInstanceUID = sop_uid
    meta.TransferSyntaxUID = ExplicitVRLittleEndian
    ds = FileDataset(str(path), {}, file_meta=meta, preamble=b"\0" * 128)
    values = {
        "SOPClassUID": CTImageStorage,
        "SOPInstanceUID": sop_uid,
        "StudyInstanceUID": STUDY_UID,
        "SeriesInstanceUID": series_uid,
        "FrameOfReferenceUID": FRAME_UID,
        "Modality": "CT",
        "ImageType": ["ORIGINAL", "PRIMARY", "AXIAL"],
        "SeriesDescription": "Synthetic CT",
        "InstanceNumber": 1,
        "Rows": pixels.shape[0],
        "Columns": pixels.shape[1],
        "ImagePositionPatient": position,
        "ImageOrientationPatient": orientation,
        "PixelSpacing": spacing,
        "SliceThickness": 99,
        "SamplesPerPixel": 1,
        "PhotometricInterpretation": "MONOCHROME2",
        "BitsAllocated": 16,
        "BitsStored": 16,
        "HighBit": 15,
        "PixelRepresentation": int(not unsigned),
        "RescaleSlope": 1,
        "RescaleIntercept": -1024,
        "RescaleType": "HU",
        "PixelData": pixels.tobytes(),
    }
    values.update(overrides)
    for key, value in values.items():
        if value is not None:
            setattr(ds, key, list(value) if isinstance(value, tuple) else value)
    dcmwrite(path, ds, enforce_file_format=True)
    return path
