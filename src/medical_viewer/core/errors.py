"""Explicit failures at DICOM input and reconstruction boundaries."""


class DicomError(Exception):
    """Base class for errors that can be presented to a dataset user."""


class DicomReadError(DicomError):
    """A directory or DICOM file could not be read."""


class SeriesSelectionError(DicomError):
    """The requested series is absent or the selection is ambiguous."""


class DicomValidationError(DicomError):
    """Images cannot form a supported, consistent HU volume."""


class PixelDecodingError(DicomError):
    """Pixel data is missing, corrupt, or lacks an available decoder."""
