# Kiến trúc ứng dụng

## M10 — Hai workspace và rendering theo viewport đang hiển thị

`ui/layout.py` tạo hai tab 2D/3D; `ui/toolbar.py` dựng toolbar riêng, các panel dựng vùng ảnh và cài đặt theo ngữ cảnh. `WorkspaceController` quản lý bố cục, panel và `visible_views`; mọi cập nhật ảnh từ `MedicalViewerApp` đi qua cổng lọc visibility này. Viewport ẩn được unmount ở client, còn camera/pipeline VTK giữ ở Python. Xem [thiết kế và bằng chứng M10](ui-workspaces.md).

## M00 — Project Initialization

Ứng dụng dùng Python, Trame với client Vue 3 và Vuetify 3. Dependency và entry point được khai báo trong `pyproject.toml`, sử dụng layout package `src/`.

Luồng khởi động:

```text
python -m medical_viewer / medical-viewer
→ __main__.main()
→ parse_config()
→ MedicalViewerApp
→ khởi tạo state và layout
→ Trame Server.start()
```

- `config.py` sở hữu cấu hình và kiểm tra tham số CLI; không tạo server hoặc đọc DICOM.
- `__main__.py` là entry point mỏng. Import module không tự khởi động ứng dụng.
- `app.py` tạo và giữ server, cấu hình, layout; quản lý việc khởi động server.
- `ui/state.py` khai báo trạng thái ban đầu được đồng bộ tới trình duyệt.
- `ui/layout.py` dựng giao diện khởi động và nhận server từ ứng dụng.

Server mặc định lắng nghe tại `127.0.0.1:8080`. Tham số `--server` tắt tự mở trình duyệt. Server chờ cho đến khi được dừng, không tự tắt vì chưa có client kết nối.

`--data-dir` được chuẩn hóa thành đường dẫn tuyệt đối theo thư mục chạy lệnh. M00 chỉ giữ cấu hình này, không yêu cầu thư mục tồn tại và không nạp dữ liệu.

## Ranh giới cho các milestone tiếp theo

- `core/` quản lý dữ liệu và hình học, không import UI, Trame hoặc VTK.
- `rendering/` chứa hạ tầng VTK và chuyển đổi dữ liệu từ `core/`.
- `visualization/` xây dựng pipeline hiển thị trên `rendering/` và `core/`.
- `controllers/` điều phối thao tác, state và viewer; không import các panel UI.
- `ui/` dựng giao diện và gọi callback được cung cấp; không xử lý voxel.
- `presets/` chứa giá trị cấu hình, không tạo đối tượng VTK.

Mảng voxel, dataset pydicom và đối tượng VTK phải ở phía Python; không đưa vào Trame state. Dữ liệu trong `data/` chỉ lưu local và được Git bỏ qua.

## Bằng chứng kiểm tra M00

- Kiểm tra RED ban đầu thất bại vì `parse_config` chưa được triển khai.
- Bộ kiểm tra hữu hạn gồm 10 test: cấu hình mặc định, ghi đè CLI, biên cổng hợp lệ/không hợp lệ, host rỗng, tham số lạ, trợ giúp CLI, import an toàn và server HTTP thực tế không cần DICOM.
- Cài editable thành công từ `pyproject.toml`; `pip check` không phát hiện dependency lỗi.
- Entry point `medical-viewer --server` đã phục vụ giao diện, xác minh bằng trình duyệt với tiêu đề và trạng thái do server cung cấp.
- Mutation testing: N/A cho milestone khởi tạo và kết nối framework này; dùng kiểm tra biên cấu hình, tiến trình server/HTTP thực tế và trình duyệt làm bằng chứng thay thế. Chưa có thuật toán dữ liệu hoặc pipeline hiển thị.

Tham khảo API khởi tạo và layout: [Trame documentation](https://kitware.github.io/trame/guide/intro/getting_started.html).

## M01 — DICOM Data Loading

API dữ liệu nằm trong `core/dicom_loader.py`:

- `scan_series(directory)` trả về `ScanResult`: các `DicomSeries` theo SeriesInstanceUID, file không phải DICOM và lỗi header. Chỉ đọc header, không giải mã pixel.
- `select_series(result, series_uid)` chọn đúng UID. Chỉ tự chọn khi có duy nhất một series; không tự chọn series lớn nhất.
- `load_series(series)` kiểm tra toàn bộ header, xây dựng hình học rồi giải mã từng file vào mảng đích `float32`. Không giữ pixel của tất cả dataset pydicom cùng lúc.

`Volume` chứa mảng HU, hình học, SeriesInstanceUID, FrameOfReferenceUID và danh sách file đã sắp xếp. `DatasetController` sở hữu volume hiện tại và chạy I/O/giải mã ở worker thread. Chỉ thay volume sau khi nạp thành công; lỗi dữ liệu hoặc thiếu RAM giữ nguyên volume cũ. UI nhận callback từ `app.py`, không import loader.

### Quy ước hình học

Mảng dùng thứ tự `(k, j, i) = (lát, hàng, cột)`, đôi khi viết tắt là `zyx`; đây không phải các trục giải phẫu cố định khi ảnh oblique. Spacing theo cùng thứ tự, đơn vị mm. Origin là ImagePositionPatient của lát đầu sau khi sắp xếp. Tọa độ bệnh nhân dùng LPS.

Hai vector ImageOrientationPatient lần lượt chỉ hướng tăng chỉ số cột và tăng chỉ số hàng. Pháp tuyến là tích có hướng của hai vector đó; sắp xếp theo phép chiếu ImagePositionPatient lên pháp tuyến. Khoảng cách lát lấy từ vị trí thực tế, không dùng InstanceNumber, tên file hoặc SliceThickness. Quy ước này dựa trên [DICOM Image Plane Module](https://dicom.nema.org/medical/dicom/current/output/chtml/part03/sect_c.7.6.2.html).

Direction có các cột theo thứ tự `(pháp tuyến, hướng tăng hàng, hướng tăng cột)`. Affine 4×4 có phần tuyến tính `direction @ diag(spacing)` và phần tịnh tiến `origin`; ánh xạ chỉ số voxel bắt đầu từ 0 sang LPS. `voxel_to_patient` và `patient_to_voxel` hỗ trợ cả chỉ số liên tục.

Dung sai hướng là `1e-4`; spacing trong mặt phẳng được so với `atol=1e-6`, `rtol=1e-5`. Tọa độ cách nhau tối đa `1e-3 mm` được coi là trùng. Kiểm tra gap dùng `atol=1e-3 mm`, `rtol=1e-3`; độ trôi tích lũy cũng được kiểm tra để affine không che mất sai lệch hình học. Dịch chuyển trong mặt phẳng quá `1e-3 mm` cần resampling và bị từ chối.

### Chuyển đổi pixel

Pixel được pydicom giải mã theo signedness và BitsStored; sau đó áp dụng rescale riêng cho từng ảnh trước khi ghi `float32`. Giữ giá trị HU âm và phần thập phân; không đảo HU vì MONOCHROME1, không áp dụng window/level và không thay giá trị padding. RescaleSlope/Intercept là bắt buộc và phải hữu hạn, slope khác 0.

Đơn vị phải là HU rõ ràng, hoặc được xác định từ CT ORIGINAL, không LOCALIZER, không multi-energy theo [DICOM CT Image Module](https://dicom.nema.org/medical/dicom/current/output/chtml/part03/sect_C.8.2.html). Không coi mọi CT derived là HU khi thiếu RescaleType. Modality LUT sequence chưa hỗ trợ. Hành vi rescale tham khảo [pydicom apply_rescale](https://pydicom.github.io/pydicom/stable/reference/generated/pydicom.pixels.apply_rescale.html).

M01 chỉ hỗ trợ classic single-frame CT Part 10, pixel 16-bit monochrome và stack đều, không shear. Enhanced/multiframe, localizer, stack không đều hoặc cần resampling được báo lỗi rõ. Missing/corrupt pixel hoặc thiếu codec làm hỏng toàn bộ lần nạp, không âm thầm bỏ lát.

### Bằng chứng kiểm tra M01

- DICOM tổng hợp kiểm tra nhiều series, metadata sai/thiếu, signed 12-bit/16-bit, unsigned, slope âm, HU fractional, RLE, oblique, trùng vị trí, spacing và shear, CLI JSON, workflow UI và giữ dữ liệu khi lỗi.
- Dữ liệu local được nạp thành volume `569 × 512 × 512`, `float32`, spacing `(0.625, 0.498047, 0.498047) mm`, HU từ `-3024` đến `3071`, không có lỗi quét. Đối chiếu toàn bộ pixel và vị trí lát đầu, giữa, cuối với dữ liệu gốc.
- Trình duyệt thực tế đã quét hai series tổng hợp, chọn và nạp cả hai, quan sát metadata/HU thay đổi đúng, và xác minh đổi thư mục chưa quét lại báo lỗi mà giữ volume cũ.
- Stryker không áp dụng cho Python; dùng biến thể có kiểm soát trong bản sao package tạm. Test bắt được 12/12 biến thể hành vi: sort theo z, đảo thứ tự, tráo hướng hàng/cột, bỏ affine spacing, chấp nhận vị trí trùng, bỏ kiểm tra drift/shear, bỏ rescale, cắt HU sang số nguyên, chấp nhận UID trùng/đơn vị không phải HU và mất volume cũ khi lỗi. Đây là kiểm tra mutation có mục tiêu, không phải điểm số toàn bộ source.

## M02 — VTK Integration

`rendering/vtk_image.py` là ranh giới chuyển dữ liệu từ `core` sang VTK; `core` tiếp tục độc lập với Trame và VTK. `VtkImage(volume)` sở hữu `Volume` và tạo đúng một `vtkImageData` để các pipeline cùng sử dụng.

### Scalar và hình học

- Chỉ nhận NumPy native `float32`, 3D, kích thước dương, C-contiguous, aligned và writable. Những đầu vào không phù hợp báo `VtkConversionError`; không tự chuẩn hóa bằng cách sao chép hoặc cast.
- Dùng `data.reshape(-1)` làm view và `numpy_to_vtk(..., deep=False, array_type=VTK_FLOAT)`. Scalar một component mang tên `HU`; giữ nguyên HU âm và phần thập phân, không áp dụng rescale hoặc window/level lần nữa.
- Dimensions và spacing đảo thứ tự từ `(k, j, i)` sang `(i, j, k)`. Direction đảo thứ tự cột tương ứng. Origin LPS giữ nguyên; buffer voxel không transpose.
- Kết quả thỏa `VTK(i, j, k) = Volume.data[k, j, i]`; tọa độ vật lý VTK tại `(i, j, k)` bằng `Volume.geometry.voxel_to_patient((k, j, i))`.
- Kiểm tra origin/spacing/direction có đúng kích thước, hữu hạn, spacing dương và direction trực chuẩn trước khi tạo ảnh. Chỉ chấp nhận đơn vị HU.

Thông tin về direction và ánh xạ index sang tọa độ vật lý: [vtkImageData reference](https://vtk.org/doc/nightly/html/classvtkImageData.html). Cơ chế chia sẻ buffer và yêu cầu giữ tham chiếu NumPy: [VTK numpy_support](https://docs.vtk.org/en/v9.7.0/api/python/vtkmodules/vtkmodules.util.numpy_support.html).

### Quyền sở hữu và thay dataset

`DatasetController` giữ một owner `VtkImage`. `volume` và `vtk_image` là các property chỉ đọc, lấy từ cùng owner; không xây dựng lại ảnh khi viewer truy cập. Trước khi nạp, cả hai là `None`.

Loader và converter chạy ở worker thread. Khi cả NumPy volume, ảnh VTK và metadata đã sẵn sàng, controller thay owner một lần trên event loop. Nếu đọc, chuyển đổi hoặc cấp phát thất bại, giữ nguyên cặp dữ liệu và metadata trước đó. Không cache các dataset lịch sử.

Owner giữ `Volume`; đối tượng ảnh cũng giữ tham chiếu trực tiếp tới mảng NumPy. Khi thay dataset, pipeline/viewer cần cập nhật input sang `app.dataset.vtk_image` mới. Nếu input cũ còn được giữ, bộ nhớ cũ tiếp tục hợp lệ; giải phóng khi hết tham chiếu. Không đưa ảnh VTK hoặc scalar vào Trame state.

Các viewer dùng dữ liệu như input và không sửa voxel tại chỗ. Nếu sau này có chức năng sửa trực tiếp buffer NumPy, cần đánh dấu scalar/image `Modified()` để VTK làm mới các cache và pipeline liên quan.

### Bằng chứng kiểm tra M02

- Kiểm tra scalar type/component/name, mọi HU và thứ tự voxel, direction, dimensions, spacing, origin, tọa độ liên tục thuận/nghịch và bounds cho ảnh axial/oblique.
- Kiểm tra địa chỉ và vùng nhớ NumPy/VTK trùng nhau; hai pipeline dùng cùng ảnh; buffer vẫn sống sau khi bỏ owner Python hoặc khi chỉ còn pipeline giữ input; buffer được giải phóng sau tham chiếu cuối.
- Kiểm tra thay dataset, giữ input cũ hợp lệ, và không thay cặp Volume/VTK khi chuyển đổi lỗi hoặc thiếu RAM.
- Bộ local `569 × 512 × 512` chuyển thành VTK `(512, 512, 569)`, spacing `(0.498047, 0.498047, 0.625) mm`, HU `[-3024, 3071]`. Toàn bộ scalar khớp NumPy; buffer nguồn `596639744` byte được dùng chung, không sao chép voxel. Đối chiếu tọa độ tại lát đầu, giữa và cuối.
- Mutation có mục tiêu trên bản sao package tạm: test phát hiện 12/12 biến thể, gồm deep copy, sai thứ tự flatten/dimensions/spacing/direction, bỏ origin, đổi kiểu scalar, chấp nhận hình học sai, tạo lại ảnh cho mỗi viewer và làm mất dataset khi converter lỗi. Phạm vi này không đại diện cho toàn bộ source.

## M03 — 2D Slice Visualization

- `rendering/scene.py`: renderer, offscreen render window, interactor và giải phóng tài nguyên.
- `rendering/camera.py`: fit mặt phẳng gốc theo hình học LPS, parallel camera và dịch camera khi đổi slice.
- `rendering/interaction.py`: ánh xạ native mouse event cho pan, zoom và đổi lát.
- `visualization/slice_viewer.py`: một mapper/actor dùng chung ảnh M02, chọn lát và display Window/Level mặc định.
- `controllers/slice.py`: đồng bộ chỉ số lát từ slider/wheel, state nhỏ và remote-frame callback.
- `ui/panels/slice_panel.py` và `ui/widgets/vtk_view.py`: control và remote view, không xử lý voxel.

`app.py` tạo scene, viewer và controller; nối `DatasetController.on_loaded` tới slice controller và remote-frame callback tới `VtkRemoteView.update`. Việc thông báo nạp dữ liệu không phụ thuộc so sánh metadata, nên nạp lại series giống nhau vẫn thay input viewer.

Thao tác GPU/render diễn ra trên thread ứng dụng sau khi worker trả volume/ảnh VTK. Interactor initialize lúc server ready; scene close lúc server exited. Không gọi `interactor.Start()` vì Trame sở hữu event loop.

Chi tiết pipeline, giới hạn mặt phẳng gốc và kiểm thử: [visualization.md](visualization.md).

## M05 — MPR

- `SliceViewer` nhận tùy chọn `plane` để tái sử dụng actor/WW-WL/zoom và thêm mapper cắt theo các trục giải phẫu LPS. Chế độ native M03 tiếp tục hoạt động độc lập.
- `MprViewer` sở hữu ba scene/viewer, cùng một ảnh VTK và điểm giao LPS liên tục. Phạm vi cuộn tính từ giao của đường trục LPS với extent voxel thực, kể cả ảnh oblique.
- `MprController` kế thừa hành vi WW/WL/preset của `SliceController`; điều phối crosshair, state ba vị trí, camera riêng và callback render ba khung.
- `ui/widgets/controls.py` dựng bộ điều khiển M04 chung. `ui/panels/mpr_panel.py` dựng ba khung, nhãn giải phẫu và slider tọa độ mm. Mỗi `VtkRemoteView` có ref riêng.
- `MedicalViewerApp` nối callback nạp dữ liệu vào MPR, cập nhật ba remote view, khởi tạo và đóng cả ba scene theo vòng đời server. Các alias `scene`, `slice_viewer`, `remote_view` trỏ về khung Axial cho các consumer trước đó.

## M06 — MIP

- `visualization/mip_viewer.py`: mở rộng `SliceViewer` bằng chế độ Slice/Full MIP/Thin Slab MIP trên cùng mapper, định nghĩa mode và chuẩn hóa độ dày mm. Full MIP neo khoảng chiếu vào physical bounds; thin slab neo vào crosshair.
- `MprViewer`: tạo ba `MipViewer`, cung cấp giới hạn độ dày theo LPS và áp dụng cài đặt chung cho ba hướng; không sao chép input HU.
- `MprController`: đồng bộ mode/thickness vào state, yêu cầu render khi đổi cài đặt, tái sử dụng WW/WL/preset và tọa độ crosshair.
- `ui/panels/mpr_panel.py`: thêm selector mode và slider slab mm vào workspace ba khung. Chỉ đồng bộ giá trị nhỏ qua Trame; phép max/nội suy chạy trên VTK phía server.

## M07 — Volume Rendering

- `presets/volume.py`: các điểm màu RGB và độ đục theo HU cho Bone, Soft Tissue, CTA; độc lập với preset WW/WL 2D.
- `rendering/transfer_function.py`: tạo `vtkColorTransferFunction` và `vtkPiecewiseFunction`, áp dụng hệ số màu/độ đục trên thuộc tính hiển thị.
- `visualization/volume_renderer.py`: một `vtkGPUVolumeRayCastMapper`, `vtkVolumeProperty`, `vtkVolume` và scene riêng; gắn trực tiếp input M02, camera phối cảnh theo LPS, Composite hoặc Maximum Intensity.
- `rendering/interaction.py`: trackball camera, công cụ chuột trái Rotate/Pan/Zoom, giữa/phải/cuộn; chặn phím thoát native VTK trong web và ánh xạ R tới Reset Camera.
- `controllers/volume.py`: điều phối `volume_*` state, preset, màu, opacity, Shading, mode và camera; không chỉnh state MPR. Chỉ gửi frame khi cấu hình thay đổi; từ chối control khi busy/no-data và khôi phục state hợp lệ khi đầu vào sai.
- `ui/panels/volume_panel.py`: workspace 3D và panel cài đặt riêng từ M10.
- `MedicalViewerApp.set_image`: gắn cùng ảnh vào MPR và 3D sau khi nạp thành công. Callback render 2D/3D riêng; khởi tạo lười và đóng đủ bốn scene theo vòng đời server. Mapper/actor tái sử dụng khi thay dataset.

VTK và voxel ở Python; GPU texture do mapper quản lý và giải phóng cùng scene. Không tạo mesh, segmentation hoặc volume HU thứ hai. Chi tiết và kiểm thử M07: [visualization.md](visualization.md).

## M11 — Freeform Volume Clipping (thay thế M08)

`core/volume_mask.py` chiếu tâm voxel IJK bằng ma trận model/view/projection chụp lúc bắt đầu nét vẽ; thực hiện perspective divide, giới hạn near/far và kiểm tra polygon even-odd. Raster nhỏ giúp tra cứu nhanh; các ô sát biên được kiểm tra bằng hình học liên tục theo từng hàng cạnh. Xử lý theo chunk cố định để không tạo mảng tọa độ toàn volume.

`rendering/clipping.py` sở hữu một mask `uint8` dùng chung bộ nhớ với `vtkImageData`, gắn vào binary mask input của mapper. Mỗi lần cắt lưu delta bit nén, giới hạn theo số bước và byte. Undo/Redo chỉ đổi mask; không chỉnh input HU, camera hoặc property. Reset bỏ mask và lịch sử; close bỏ owner và tài nguyên VTK.

`VolumeController` quản lý token/epoch/camera snapshot, chạy chuẩn bị delta ở worker và chỉ commit khi gesture/dataset còn hợp lệ. Kết quả hoặc lỗi từ worker cũ không được cập nhật dataset mới. UI giữ preview ở canvas client; không gửi RPC cho từng điểm. Các control plane M08 và đường xử lý drag mặt phẳng đã được bỏ. Chi tiết và kiểm tra: [freeform-clipping.md](freeform-clipping.md).

## M09 — Integration, lifecycle và performance

`tests/test_phase1_integration.py` đi qua application/controller/VTK thật, đếm callback remote view tại ranh giới frame routing. Weakref kiểm tra buffer được thu hồi sau reload/close; worker đang nạp sau close không được commit kết quả. `DatasetController.close` đóng owner và chặn callback muộn; `MedicalViewerApp.close` đóng scene trước khi bỏ owner. MPR ngắt input cả mapper/reslice; VolumeRenderer bỏ mapper/texture cache và input clipping. Đối tượng viewer đã close không tái sử dụng để nạp ảnh.

Full MIP cung cấp `projection_origin` cố định, được SliceViewer gọi trước khi cập nhật plane; camera và crosshair vẫn theo LPS riêng. Cài đặt 3D trùng không tạo lại transfer function. Test AST giữ chiều phụ thuộc và phát hiện chu trình import nội bộ.

`scripts/benchmark_phase1.py` là CLI hữu hạn, đo load/render/CPU/RSS/DRM GPU và ba chu kỳ dataset; không nằm trên đường chạy UI bình thường. `ui/assets/profile.js` chỉ hoạt động khi URL có `profile`, ghi frame/latency vào panel browser, không xuất voxel/định danh hoặc gửi telemetry. Package data bảo đảm script được đóng gói. Phương pháp, số đo và giới hạn trong [performance.md](performance.md).
