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
        self._data_root = Path(state.dataset_directory).expanduser().resolve()
        self.refresh_patients()

    def refresh_patients(self, **_) -> None:
        """List patient IDs without inspecting DICOM headers or pixels."""
        if self._closed or self.state.dataset_busy or self.state.clip_busy or self.state.clip_drawing:
            return
        try:
            patients = sorted(
                path.name for path in self._data_root.iterdir()
                if path.is_dir() and not path.is_symlink()
            ) if self._data_root.exists() else []
            with self.state:
                self.state.patient_ids = patients
                self.state.patient_list_error = ""
        except OSError as error:
            with self.state:
                self.state.patient_ids = []
                self.state.patient_list_error = f"Không thể đọc danh sách bệnh nhân: {error}"

    def show_patient_browser(self, **_) -> None:
        if self._closed or self.state.dataset_busy or self.state.clip_busy or self.state.clip_drawing:
            return
        self.refresh_patients()
        with self.state:
            self.state.patient_browser_visible = True
            self.state.dataset_error = ""

    async def open_patient(self, patient_id: str, **_) -> None:
        """Scan and load one listed patient, then reveal the image viewer."""
        if self._closed or self.state.dataset_busy or self.state.clip_busy or self.state.clip_drawing:
            return
        directory = self._data_root / patient_id
        if (patient_id not in self.state.patient_ids or directory.is_symlink()
                or directory.resolve().parent != self._data_root or not directory.is_dir()):
            with self.state:
                self.state.dataset_error = "Không tìm thấy thư mục bệnh nhân. Hãy làm mới danh sách."
            return
        with self.state:
            self.state.selected_patient_id = patient_id
            self.state.dataset_directory = str(directory)
        await self.scan_directory()
        if self._closed or self.state.dataset_error:
            return
        candidates = [series for series in self._scan.series if series.modality == "CT"]
        if not candidates:
            with self.state:
                self.state.dataset_error = "Thư mục bệnh nhân không có series CT được hỗ trợ."
            return
        self.state.selected_series_uid = max(candidates, key=lambda series: series.instance_count).uid
        previous_image = self._image
        await self.load_selected_series()
        if not self._closed and self._image is not previous_image:
            with self.state:
                self.state.loaded_patient_id = patient_id
                self.state.patient_browser_visible = False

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
        if self._closed or self.state.dataset_busy or self.state.clip_busy or self.state.clip_drawing:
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
        if self._closed or self.state.dataset_busy or self.state.clip_busy or self.state.clip_drawing:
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
