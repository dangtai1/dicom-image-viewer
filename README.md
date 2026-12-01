# Trame DICOM CT Viewer

Ứng dụng Trame hỗ trợ xem CT DICOM theo ba mặt phẳng Axial, Coronal, Sagittal và dựng hình thể tích 3D trực tiếp bằng VTK.

Đã triển khai **M00–M11**: danh sách bệnh nhân, hai workspace **2D Viewer** và **3D Viewer**, nạp DICOM thành volume HU và remote rendering. 2D có Overview ba mặt phẳng, phóng lớn từng khung, MPR/MIP, crosshair, Window/Level và camera riêng. 3D có Composite/MIP, preset, màu sắc, độ đục, Shading và Freeform Clipping. Các cài đặt nằm trong panel đóng/mở theo ngữ cảnh; chuyển tab giữ trạng thái và chỉ render viewport đang hiển thị.

## Cài đặt

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e .
```

Các dependency được khai báo trong `pyproject.toml`. Cài đặt editable (`-e`) cho phép phát triển trực tiếp package trong `src/medical_viewer/`.

## Chạy ứng dụng

```bash
.venv/bin/python -m medical_viewer
```

Hoặc dùng entry point sau khi cài đặt:

```bash
.venv/bin/medical-viewer
```

Mặc định server chạy tại `http://127.0.0.1:8080` và tự mở trình duyệt ở trang **Danh sách bệnh nhân**. Trang này liệt kê các thư mục con trực tiếp trong `data/`, lấy tên thư mục làm ID. Ảnh DICOM chỉ được quét và nạp khi nhấp đúp vào một bệnh nhân.

Để chạy mà không tự mở trình duyệt, đổi host/port hoặc cấu hình thư mục dữ liệu:

```bash
.venv/bin/python -m medical_viewer --server --host 127.0.0.1 --port 8081 --data-dir ./data
```

Truy cập `http://127.0.0.1:8081` sau khi server khởi động. Dừng server bằng `Ctrl+C`.

| Tham số | Mặc định | Ý nghĩa |
| --- | --- | --- |
| `--host` | `127.0.0.1` | Địa chỉ server lắng nghe |
| `--port` | `8080` | Cổng HTTP, từ 1 đến 65535 |
| `--data-dir` | `./data` | Thư mục gốc chứa các thư mục bệnh nhân, tính theo thư mục chạy lệnh |
| `--server` | Không bật | Tắt tự mở trình duyệt |

Không cần có thư mục dữ liệu hoặc file DICOM để khởi động server. Dữ liệu local trong `data/` được bỏ qua bởi Git.

## Nạp DICOM — M01

1. Chạy `.venv/bin/python -m medical_viewer`. Trang đầu liệt kê mỗi thư mục con trong `data/` thành một bệnh nhân. Ví dụ `data/e1a1bccc-20d29d26-a62f8ebd-75873338-70cb38b6/` hiện ID `e1a1bccc-20d29d26-a62f8ebd-75873338-70cb38b6`.
2. Nhấp đúp vào ID (hoặc chọn dòng và nhấn Enter). Ứng dụng tự quét DICOM trong thư mục và các thư mục con, nạp ảnh rồi chuyển sang màn hình MPR/3D. Nếu có nhiều series, mặc định mở series CT có nhiều ảnh nhất; có thể chọn series khác rồi bấm **Nạp series**.
3. Bấm **Danh sách bệnh nhân** để quay lại và mở người khác. Thêm thư mục bệnh nhân mới rồi bấm **Làm mới** để cập nhật danh sách mà không cần khởi động lại server.

Thư mục dữ liệu rỗng hoặc chưa tồn tại vẫn cho phép khởi động và hiển thị danh sách rỗng. File ở thư mục gốc và thư mục liên kết (symlink) không được liệt kê như bệnh nhân. Mỗi lần mở chỉ nạp ảnh của một bệnh nhân.

M01 hỗ trợ DICOM Part 10 CT Image Storage, một frame mỗi file, pixel monochrome 16-bit và stack đều, không có shear. Loader quét đệ quy không phụ thuộc đuôi file, báo số file bị bỏ qua hoặc lỗi header, kiểm tra tính nhất quán rồi sắp xếp theo vị trí không gian. Slope/intercept được áp dụng riêng cho từng lát cắt.

Đầu ra `Volume.data` là NumPy `float32`, thứ tự `(lát, hàng, cột)`. `Volume.geometry` lưu spacing theo cùng thứ tự, origin LPS, direction và affine chuyển từ chỉ số mảng sang tọa độ bệnh nhân. Voxel được giữ ở phía Python trong `app.dataset.volume`; chỉ metadata nhỏ được đồng bộ với UI.

Lát trùng vị trí, spacing không đều, thiếu metadata, localizer, enhanced/multiframe CT hoặc đơn vị rescale không xác định là HU sẽ báo lỗi. M01 chưa resample dữ liệu. Nạp lỗi giữ nguyên volume trước đó.

Ảnh uncompressed và RLE có kiểm thử giải mã; các transfer syntax khác cần decoder tương ứng được pydicom hỗ trợ. Thiếu decoder sẽ báo lỗi, không bỏ qua lát cắt.

Kiểm tra bằng CLI sau khi cài package:

```bash
# Liệt kê series và các vấn đề khi quét
.venv/bin/python scripts/inspect_dicom.py ./data

# Nạp khi thư mục chỉ có một series
.venv/bin/python scripts/inspect_dicom.py ./data --load

# Chọn chính xác một series từ danh sách UID
.venv/bin/python scripts/inspect_dicom.py ./data --series-uid YOUR_SERIES_UID
```

Script xuất metadata và thống kê volume dưới dạng JSON; không xuất mảng voxel.

## Tích hợp VTK — M02

`rendering/vtk_image.py` cung cấp `VtkImage(volume)`: tạo một `vtkImageData` và giữ nguồn NumPy còn sống. Scalar VTK mang tên `HU`, kiểu `VTK_FLOAT`, dùng chung bộ nhớ voxel `float32` với NumPy.

| Thuộc tính | Volume NumPy | vtkImageData |
| --- | --- | --- |
| Thứ tự trục | `(lát, hàng, cột)` | `(x, y, z) = (cột, hàng, lát)` |
| Kích thước | `data.shape` | `data.shape[::-1]` |
| Spacing | `(slice, row, column)` | `(column, row, slice)` |
| Origin | LPS, mm | Giữ nguyên LPS, mm |
| Direction | Các cột theo trục mảng | Đảo thứ tự các cột |

Không transpose hoặc rescale lại voxel. Mỗi lần nạp thành công tạo một cặp Volume/VTK hoàn chỉnh; các viewer lấy chung đối tượng từ `app.dataset.vtk_image`. Trước khi nạp, giá trị này là `None`. Khi đổi dataset, viewer cần gắn lại input mới; input cũ vẫn hợp lệ nếu còn được giữ tham chiếu.

Converter nhận buffer native `float32`, C-contiguous, aligned và writable do loader M01 cung cấp. Buffer không phù hợp hoặc hình học không hợp lệ sẽ báo `VtkConversionError`, không tự cast/copy. Nếu chuyển đổi lỗi, ứng dụng giữ nguyên volume, ảnh VTK và metadata trước đó. VTK objects ở phía Python, không đưa vào Trame state.

## Xem lát cắt 2D — M03

Pipeline gốc M03 hiển thị mặt phẳng acquisition Axial bằng `SliceViewer(scene)`, mặc định ở lát giữa. Từ M05, giao diện chính sử dụng ba khung MPR theo LPS, được mô tả bên dưới. Các binding pan, zoom và WW/WL vẫn được tái sử dụng.

| Thao tác | Kết quả |
| --- | --- |
| Slider **Lát cắt** | Chọn lát, bộ đếm hiển thị từ 1 đến N |
| Cuộn chuột trên ảnh | Cuộn lên tăng lát, cuộn xuống giảm lát; dừng tại hai đầu stack |
| Kéo chuột trái | Pan hoặc Window/Level theo chế độ đã chọn |
| Kéo chuột giữa | Pan ảnh |
| Kéo chuột phải | Zoom liên tục |
| **Phóng to** / **Thu nhỏ** | Đổi zoom theo hệ số 1.2 |
| **Reset Camera** | Căn giữa lát hiện tại và fit theo kích thước viewport hiện tại |

Zoom, pan và Window/Level được giữ khi đổi lát. Nạp dataset mới hoặc nạp lại sẽ chọn lại lát giữa, reset camera và đưa Window/Level về **400/40 HU**.

Chế độ gốc M03 giữ nguyên direction và spacing, kể cả ảnh oblique. MPR M05 cắt theo các mặt phẳng giải phẫu LPS cố định và nội suy ảnh oblique khi hiển thị.

Render được thực hiện trên server qua `VtkRemoteView`; browser nhận ảnh render, không nhận toàn bộ voxel. Server cần backend OpenGL/EGL hoạt động. Đã xác minh offscreen rendering bằng EGL trong môi trường hiện tại.

## Window/Level — M04

Hai slider **Window Width (WW)** và **Window Level (WL)** thay đổi độ tương phản và độ sáng ngay trên ảnh. Giá trị hiện tại hiển thị bên dưới slider, đơn vị HU. WW từ **1 đến 10000**, WL từ **-5000 đến 5000**, bước 1 HU; đây là giới hạn điều khiển của ứng dụng, không phải giới hạn dữ liệu HU.

| Preset | WW | WL |
| --- | ---: | ---: |
| Brain | 80 | 40 |
| Bone | 2000 | 500 |
| Soft Tissue (mặc định) | 400 | 40 |
| CTA | 700 | 200 |

Trong **2D Viewer**, bấm công cụ **W/L** rồi kéo trên ảnh: sang phải tăng WW (4 HU/pixel), sang trái giảm WW; kéo lên tăng WL (2 HU/pixel), kéo xuống giảm WL. Nút **Window/Level** mở panel hai slider. Chuột giữa vẫn pan, chuột phải zoom, cuộn vẫn đổi lát. Chọn **Pan** để khôi phục thao tác chuột trái ban đầu.

Slider, preset và kéo chuột luôn đồng bộ. Giá trị ngoài preset hiển thị **Tùy chỉnh**. **Reset Window/Level** đưa về 400/40 HU, giữ lát hiện tại và camera; **Reset Camera** giữ WW/WL. Phím **R** khi tương tác trong khung ảnh cũng reset WW/WL. Các control bị khóa khi chưa có ảnh hoặc đang nạp dữ liệu.

Window/Level chỉ thay đổi thuộc tính hiển thị `vtkImageProperty`; không thay input VTK, không rescale lại và không sửa voxel HU gốc. WW/WL quá giới hạn được clamp; đầu vào không hữu hạn hoặc không phải số bị từ chối và giao diện trở lại giá trị hợp lệ trước đó.

## MPR — M05

Sau khi nạp series, **Axial**, **Coronal** và **Sagittal** cùng dùng một volume HU và giao nhau tại tâm vật lý của volume. Tab **2D Viewer** mở Overview ba mặt phẳng; màn hình rộng xếp ba cột, màn hình hẹp hơn xếp Axial bên trái và hai mặt phẳng còn lại bên phải. Nút phóng lớn trên tiêu đề khung (hoặc nhấp đúp tiêu đề) mở riêng mặt phẳng đó. Bấm **Overview** để trở lại ba khung. Volume nằm riêng trong tab **3D Viewer**.

| Khung | Tọa độ mặt phẳng | Trên / dưới | Trái / phải màn hình |
| --- | --- | --- | --- |
| Axial | S (LPS Z) | A / P | R / L |
| Coronal | P (LPS Y) | S / I | R / L |
| Sagittal | L (LPS X) | S / I | A / P |

Vị trí LPS của từng mặt phẳng được hiển thị cạnh slider bên dưới ảnh. Crosshair màu xanh dương biểu thị Axial, xanh lá biểu thị Coronal, đỏ biểu thị Sagittal.

- Chọn **Crosshair** trên toolbar 2D, rồi bấm hoặc kéo trong ảnh để chọn điểm giao. Hai mặt phẳng còn lại tự dịch đến cùng điểm LPS; điểm ngoài footprint ảnh được bỏ qua.
- Slider **Vị trí … (mm)** hoặc cuộn chuột thay đổi tọa độ của khung đang thao tác, giữ hai tọa độ LPS còn lại. Cuộn lên tăng tọa độ, cuộn xuống giảm. Bước cuộn tính từ hình học voxel, kể cả spacing bất đẳng hướng và ảnh oblique.
- Giới hạn slider/cuộn là đoạn đi qua crosshair nằm trong volume thật, không chỉ bounding box. Với ảnh oblique, giới hạn có thể thay đổi khi di chuyển crosshair. Slider bị khóa nếu đoạn đó chỉ còn một điểm.
- **Pan**, **Window/Level**, chuột giữa pan và chuột phải zoom hoạt động ở cả ba khung. WW/WL, preset và Reset Window/Level đồng bộ tức thời cho cả ba.
- Các nút **Phóng to**, **Thu nhỏ** và **Reset Camera** chỉ tác động camera của khung tương ứng. Di chuyển crosshair, đổi vị trí lát hoặc chỉnh WW/WL giữ pan/zoom; Reset Camera giữ điểm LPS và WW/WL.
- Nạp dataset mới hoặc nạp lại đưa điểm giao về tâm volume, reset ba camera và WW/WL về Soft Tissue 400/40 HU.

MPR sử dụng mặt phẳng giải phẫu cố định, không phụ thuộc trục I/J/K của dữ liệu. Nội suy tuyến tính chỉ tạo ảnh hiển thị 2D, không tạo ba bản sao volume và không thay HU gốc. Chưa hỗ trợ xoay mặt phẳng tùy ý. Chiếu thick-slab được bổ sung ở M06 bên dưới.

## MIP — M06

Chọn **Chế độ 2D** để chuyển cả ba khung Axial, Coronal và Sagittal:

| Chế độ | Vùng chiếu |
| --- | --- |
| Slice | Một mặt phẳng tại tọa độ crosshair hiện tại, như M05 |
| Full Volume MIP | Lấy HU cực đại theo từng tia xuyên toàn bộ volume |
| Thin Slab MIP | Lấy HU cực đại trong khoảng từ `vị trí − độ dày/2` đến `vị trí + độ dày/2` |

Trong **Thin Slab MIP**, mở panel **MIP / Slab** để chỉnh **Độ dày Slab (mm)** chung cho ba hướng, bước **0.1 mm**. Giá trị nhỏ nhất 0.1 mm; giá trị lớn nhất tính theo chiều dài lớn nhất của volume trong LPS, làm tròn lên 0.1 mm. Mặc định 10 mm hoặc giới hạn volume nếu nhỏ hơn. Control độ dày bị khóa khi ở Slice/Full Volume MIP, chưa nạp ảnh hoặc đang nạp.

Slab đặt tâm tại crosshair và di chuyển khi cuộn hoặc đổi vị trí. Phần slab vượt ngoài volume không tham gia phép cực đại. Full MIP bao phủ toàn volume và giữ ảnh chiếu khi chỉ thay đổi độ sâu tham chiếu; control độ dày không ảnh hưởng chế độ này.

Window/Level, preset, crosshair, pan/zoom và Reset Camera dùng chung với M04–M05. Chuyển chế độ giữ vị trí LPS, camera, WW/WL và độ dày đã chọn. Nạp dataset mới/nạp lại đưa về Slice, tâm volume, camera mặc định, Soft Tissue và độ dày mặc định theo giới hạn mới.

Crosshair trong MIP là vị trí tham chiếu dùng để đặt slab hoặc trở về Slice; nó không biểu thị độ sâu voxel có HU lớn nhất. Chọn điểm vẫn diễn ra trên mặt phẳng tham chiếu và bỏ qua điểm ngoài footprint mặt phẳng đó.

MIP lấy cực đại **trước** khi áp dụng WW/WL, dùng nội suy tuyến tính và lấy mẫu dọc tia. Ảnh oblique được chiếu theo LPS thật, không lấy cực đại nhầm theo trục mảng I/J/K. Kết quả oblique là cực đại của các mẫu nội suy, có sai số lấy mẫu ở biên; HU gốc không bị sửa hoặc chuyển thành ảnh màu trong volume. Các mapper tiếp tục chia sẻ một input VTK.

## Volume Rendering — M07

Khung **Volume 3D** chiếm vùng ảnh trong tab **3D Viewer** và dùng chung `vtkImageData` HU từ M02. GPU ray casting dựng trực tiếp volume trong không gian vật lý LPS, không segmentation hoặc tạo mesh.

- **Preset 3D**: Bone (mặc định), Soft Tissue, CTA; mỗi preset có bảng màu và độ đục theo HU.
- **Chế độ 3D**: Composite tổng hợp màu/độ đục dọc tia; MIP 3D lấy cường độ cực đại theo hướng nhìn camera hiện tại.
- Mở panel **Hiển thị 3D** để chỉnh **Độ đục 3D**, Shading và hệ số đỏ/lục/lam từ 0 đến 1. Độ đục 0% trong suốt, 100% dùng độ đục gốc của preset.
- **Shading 3D (Composite)** bật/tắt chiếu sáng. MIP 3D không dùng Shading; lựa chọn được giữ khi trở lại Composite.
- Toolbar 3D chọn **Rotate**, **Pan**, **Zoom** hoặc **Lasso** cho chuột trái. Chuột giữa pan; chuột phải/cuộn zoom. Nút phóng/thu dùng hệ số 1.2. **Reset Camera 3D** hoặc phím **R** khi khung 3D nhận bàn phím khôi phục hướng nhìn, tâm và zoom.

Đổi preset reset màu RGB, độ đục và Shading, giữ camera và chế độ Composite/MIP. Reset Camera giữ cấu hình hiển thị. Nạp lại dataset đưa 3D về Bone, Composite, Rotate và camera mặc định.

Điều khiển 3D độc lập với WW/WL, preset 2D và điểm crosshair MPR. Transfer function chỉ thay cách hiển thị, không sửa HU hoặc sao chép volume. Browser nhận ảnh render qua `VtkRemoteView`; server cần OpenGL/EGL và bộ nhớ GPU phù hợp. Freeform Clipping được mô tả ở M11 bên dưới; benchmark bộ 569 lát được trình bày trong M09.

## Freeform Volume Clipping — M11

Plane Clipping đã được thay hoàn toàn bằng lasso; không còn chọn hướng Axial/Coronal/Sagittal hoặc slider vị trí mặt phẳng.

1. Mở **3D Viewer**, chọn công cụ **Lasso**. Panel **Freeform Clipping** tự mở.
2. Chọn **Remove Inside** để ẩn vùng bên trong hoặc **Remove Outside** để giữ vùng bên trong đường bao.
3. Giữ chuột trái và vẽ trực tiếp trên ảnh. Đường bao hiển thị ngay trong lúc vẽ; thả chuột để áp dụng xuyên chiều sâu theo góc nhìn hiện tại. **Esc** hủy nét vẽ; resize/đổi cửa sổ trong lúc vẽ cũng hủy nét đang dang dở.
4. Chọn **Rotate** để đổi góc nhìn rồi dùng **Lasso** cắt tiếp. Các vùng ẩn được cộng dồn.
5. **Undo**, **Redo** hoặc **Reset Clipping** khôi phục vùng hiển thị. Reset không thay camera, rendering mode hay Transfer Function. Nạp dataset mới xóa mask và lịch sử cắt.

Clipping dùng mask `uint8` riêng, chạy trong Composite và MIP 3D; giữ nguyên HU và các khung MPR. Việc tạo mask chạy ở worker, có trạng thái tiến độ và khóa thao tác xung đột. Lịch sử tối đa 32 bước / 64 MiB dữ liệu nén; khi vượt giới hạn, các lần cắt cũ vẫn giữ hiệu lực và có thể khôi phục toàn bộ bằng Reset.

Thiết kế hình học, kiểm tra trình duyệt và số đo volume 569 × 512 × 512: [M11 Freeform Clipping](docs/freeform-clipping.md).

## Kiểm tra

Chi tiết bố cục, trạng thái và kiểm tra rendering M10: [Hai workspace 2D/3D](docs/ui-workspaces.md).

```bash
.venv/bin/python -m unittest discover -s tests -v
```

Bộ kiểm tra dùng dữ liệu tổng hợp, không phụ thuộc dữ liệu local: cấu hình/HTTP của M00; DICOM/geometry/workflow của M01; giá trị HU từng voxel, hình học axial/oblique, chuyển tọa độ VTK, hai pipeline dùng chung input, chia sẻ bộ nhớ, vòng đời buffer và thay dataset an toàn của M02.

M03 kiểm tra pipeline và giá trị pixel ảnh render offscreen, camera song song, clamp lát cắt, sự kiện chuột VTK, slider state, zoom/pan/reset và nối dữ liệu vào viewer khi nạp lại. Chi tiết pipeline và bằng chứng kiểm tra: [docs/visualization.md](docs/visualization.md).

M04 kiểm tra preset/slider, biên WW/WL và đầu vào lỗi, kéo chuột VTK, reset, giữ camera/lát cắt, nạp lại dataset, pixel ảnh render và HU gốc không đổi.

M05 kiểm tra ba camera/hướng giải phẫu, dùng chung input, ảnh render oblique với HU theo tọa độ vật lý, crosshair có màu, chọn/kéo điểm liên tục, clamp trong volume oblique, cuộn/pan/zoom/reset riêng từng khung, đồng bộ WW/WL và tích hợp nạp lại dataset.

M06 đối chiếu HU chiếu theo ba hướng với NumPy `max`, kiểm tra full MIP độc lập với độ sâu crosshair, slab mm tại tâm/mép volume, nội suy oblique, dữ liệu toàn HU âm, giữ HU gốc, chuyển Slice/MIP và tích hợp controller/nạp lại. M07 kiểm tra shared input, hình học oblique, transfer function, đầu vào lỗi/clamp, pixel GPU, opacity/màu/Shading, Composite/MIP, chuột/bàn phím, camera và nạp lại dataset. Toàn bộ bộ kiểm tra hiện có **146 test tổng hợp**, gồm danh sách bệnh nhân, điều phối workspace M10 và mask/lifecycle M11.

## Integration & Performance — M09

Đã kiểm tra sáu nhóm M03–M08, chuyển mode/state và vòng đời dataset. Tối ưu cache Full MIP, bỏ dựng lại transfer function khi cài đặt không đổi và giải phóng buffer/pipeline khi đóng ứng dụng, kể cả worker đang nạp.

Benchmark CT **569 × 512 × 512** trên Intel Iris Xe: server 512px Composite khoảng **7,7 FPS**, MIP 3D **11,6 FPS**; browser đo được **6,2 FPS**, median phản hồi **141 ms** trong một lượt xoay 10 giây. Các số server/browser khác phạm vi đo. Full MIP đã cache phản hồi khoảng **8,8 ms**, frame đầu vẫn khoảng **4 giây**. Nạp/chuyển VTK **1,54–2,52 giây**, peak RSS khoảng **1,37 GiB** trong ba chu kỳ.

Chạy benchmark hữu hạn:

```bash
.venv/bin/python scripts/benchmark_phase1.py data --frames 10 --cycles 3 --output /tmp/phase1.json
```

Thêm `?profile=1` vào URL để mở diagnostics phía browser. Phương pháp, CPU/GPU/RAM, phạm vi, giới hạn và kết quả đầy đủ: [docs/performance.md](docs/performance.md). Chưa có soak test dài hạn hoặc chứng nhận hiệu năng cho GPU khác.

## Chức năng dự kiến

- Mặt phẳng cắt xiên tùy ý và nhiều mặt phẳng đồng thời.
