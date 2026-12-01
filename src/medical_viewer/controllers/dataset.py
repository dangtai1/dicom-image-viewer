"""Asynchronous dataset callbacks; voxel arrays never enter browser state."""

import asyncio
from collections.abc import Callable
from pathlib import Path

from trame_server.state import State
from vtkmodules.vtkCommonDataModel import vtkImageData

from medical_viewer.core.dicom_loader import ScanResult, load_series, scan_series, select_series
from medical_viewer.core.errors import DicomError, DicomReadError, SeriesSelectionError
from medical_viewer.core.volume import Volume
from medical_viewer.rendering.vtk_image import VtkConversionError, VtkImage


class DatasetController:
    def __init__(self, state: State, *, on_loaded: Callable[[vtkImageData], None] | None = None) -> None:
        self.state = state
        self._on_loaded = on_loaded
        self._closed = False
        self._image: VtkImage | None = None
        self._scan: ScanResult | None = None
        self._scanned_directory: Path | None = None

    @property
    def volume(self) -> Volume | None:
        return self._image.volume if self._image is not None else None

    @property
    def vtk_image(self) -> vtkImageData | None:
        """The single VTK input shared by all viewers of the current dataset."""
        return self._image.image_data if self._image is not None else None

    def _directory(self) -> Path:
        if not self.state.dataset_directory or not self.state.dataset_directory.strip():
            raise DicomReadError("Nhập đường dẫn thư mục DICOM trước khi quét.")
        return Path(self.state.dataset_directory).expanduser().resolve()

    async def scan_directory(self, **_) -> None:
        if self._closed or self.state.dataset_busy:
            return
        with self.state:
            self.state.dataset_busy = True
            self.state.dataset_error = ""
            self.state.scan_warning = ""
            self.state.scan_info = None
            self.state.series_options = []
            self.state.selected_series_uid = None
        self._scan = None
        self._scanned_directory = None
        try:
            directory = self._directory()
            result = await asyncio.to_thread(scan_series, directory)
            if self._closed:
                return
            self._scan = result
            self._scanned_directory = directory
            self.state.series_options = [
                {"title": f"{index}. {s.modality} · {s.instance_count} ảnh · {s.description or s.uid}", "value": s.uid}
                for index, s in enumerate(result.series, 1)
            ]
            self.state.scan_info = {
                "series_count": len(result.series),
                "non_dicom_files": len(result.skipped_files),
                "invalid_headers": len(result.issues),
            }
            if result.skipped_files or result.issues:
                self.state.scan_warning = (
                    f"Bỏ qua {len(result.skipped_files)} file không phải DICOM; "
                    f"{len(result.issues)} file có lỗi header. Kiểm tra dữ liệu nguồn trước khi nạp."
                )
            if not result.series:
                raise SeriesSelectionError("Không tìm thấy DICOM series trong thư mục.")
            if len(result.series) == 1:
                self.state.selected_series_uid = result.series[0].uid
        except DicomError as error:
            self.state.dataset_error = str(error)
        finally:
            with self.state:
                self.state.dataset_busy = False

    async def load_selected_series(self, **_) -> None:
        if self._closed or self.state.dataset_busy:
            return
        with self.state:
            self.state.dataset_busy = True
            self.state.dataset_error = ""
        try:
            if self._scan is None or self._directory() != self._scanned_directory:
                raise SeriesSelectionError("Thư mục đã thay đổi hoặc chưa được quét. Hãy quét lại.")
            if not self.state.selected_series_uid:
                raise SeriesSelectionError("Chọn series cần nạp.")
            series = select_series(self._scan, self.state.selected_series_uid)
            volume = await asyncio.to_thread(load_series, series)
            if self._closed:
                return
            image = await asyncio.to_thread(VtkImage, volume)
            if self._closed:
                return
            info = {
                "series_uid": volume.series_uid,
                "label": series.description or series.uid,
                "shape": list(volume.data.shape),
                "spacing": list(volume.geometry.spacing),
                "origin": list(volume.geometry.origin),
                "direction": volume.geometry.direction.tolist(),
                "hu_range": [float(volume.data.min()), float(volume.data.max())],
                "dtype": str(volume.data.dtype),
                "units": volume.units,
                "vtk_dimensions": list(image.image_data.GetDimensions()),
            }
            # Replace one owner only after both representations are ready.
            self._image = image
            self.state.volume_info = info
            if self._on_loaded is not None:
                self._on_loaded(image.image_data)
        except (DicomError, VtkConversionError) as error:
            self.state.dataset_error = str(error)
        except MemoryError:
            self.state.dataset_error = "Không đủ RAM để nạp volume. Volume đang mở được giữ nguyên."
        finally:
            with self.state:
                self.state.dataset_busy = False

    def close(self, **_) -> None:
        """Release retained dataset ownership when the application shuts down."""
        self._closed = True
        self._image = None
        self._scan = None
        self._scanned_directory = None
