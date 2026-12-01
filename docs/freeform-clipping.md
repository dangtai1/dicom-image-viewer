# M11 — Freeform Volume Clipping

M11 thay thế hoàn toàn Plane Clipping. Toolbar 3D có **Lasso**; panel có **Remove Inside**, **Remove Outside**, **Undo**, **Redo**, **Reset Clipping**. Chọn Lasso tự mở panel. Người dùng kéo chuột trái tạo đường bao, thả để áp dụng; Esc, mất focus hoặc resize hủy nét vẽ đang dang dở.

## Hình học và ý nghĩa vùng cắt

Lasso là polygon theo góc nhìn, áp dụng xuyên chiều sâu từ near tới far camera. Đây không phải segmentation theo cơ quan hoặc chỉ chọn bề mặt đầu tiên gặp tia. Remove Inside ẩn các voxel có tâm nằm trong polygon; Remove Outside giữ các voxel đó và ẩn phần còn lại. Các lần cắt cộng dồn. Muốn cắt từ góc khác, chuyển sang Rotate, xoay rồi vẽ tiếp.

Điểm browser chuẩn hóa từ góc **trên trái**. Lúc pointer-down, server chụp ma trận `camera projection × view × actor × IJK-to-LPS`, viewport và epoch dataset. Kernel NumPy chiếu tâm voxel, chia tọa độ đồng nhất, loại điểm phía sau camera/ngoài near–far. Origin, spacing, direction oblique, extent không bắt đầu từ 0, perspective và parallel đều tham gia phép chiếu.

Polygon dùng even-odd, bao gồm điểm nằm đúng trên cạnh; đường tự giao được xử lý theo cùng quy tắc như preview. Polygon không hữu hạn, ngoài viewport, dưới ba điểm, thẳng hàng hoặc trên 2048 điểm bị từ chối. Raster tối đa 2048×2048 chỉ là chỉ mục tăng tốc: ô sát cạnh được kiểm tra hình học liên tục, không lượng tử hóa quyết định cuối theo pixel. Bảng cạnh theo hàng giới hạn số cạnh cần xét cho mỗi điểm biên.

## Mask và lịch sử

Mapper giữ nguyên input HU. `FreeformClipping` tạo riêng một mask `uint8` 0/255, cùng extent/origin/spacing/direction với ảnh; NumPy và VTK dùng chung buffer. Mask được gắn qua binary `SetMaskInput`, tương thích Composite và MIP. [API binary mask của VTK](https://vtk.org/doc/nightly/html/classvtkGPUVolumeRayCastMapper.html) quy định kiểu UCHAR và hai giá trị 0/255; kiểm tra GPU của dự án xác nhận cả hai rendering mode.

Mỗi lệnh lưu **delta voxel mới bị ẩn** dưới dạng bit nén zlib. Undo đảo delta đó, giữ nguyên vùng ẩn từ các lệnh trước. Redo áp lại delta. Một nét vẽ không thay đổi mask không thêm bước và không xóa Redo. Vẽ lệnh mới sau Undo xóa nhánh Redo. Tối đa 32 bước và 64 MiB lịch sử nén, tính cả hai ngăn; khi loại bước cũ, vùng cắt của bước đó vẫn giữ hiệu lực. Reset khôi phục toàn bộ mask và xóa lịch sử.

Kernel xử lý từng chunk 262144 voxel, không tạo toàn bộ lưới tọa độ 3D. Mask dense chỉ cấp phát khi có vùng cắt đầu tiên; commit/Undo/Redo dùng scratch cố định nhỏ. Giải nén, kiểm tra và cấp phát scratch được thực hiện trước khi sửa mask. Reset/reload/close bỏ owner mask và lịch sử. VTK giữ tham chiếu mask trong cache texture ngay cả sau khi tháo input; Reset vì vậy gọi `ReleaseGraphicsResources` để giải phóng cache. Frame tiếp theo có thể phải upload lại texture HU; buffer HU và camera/Transfer Function không đổi. Close cũng giải phóng tài nguyên đồ họa của scene.

## Tương tác và vòng đời

Preview canvas hỗ trợ DPR và pointer capture, vẽ ngay ở client với `requestAnimationFrame`. Không gọi RPC cho mỗi điểm; mỗi nét hoàn tất dùng hai RPC begin/apply, hoặc begin/cancel khi hủy. Canvas chặn event tới VTK trong chế độ Lasso để không rotate camera, và đóng đường bao bằng đoạn nối cuối–đầu.

Tạo delta chạy bằng `asyncio.to_thread`; UI hiển thị trạng thái đang áp dụng. Control camera, workspace, dataset và lịch sử bị khóa khi vẽ/xử lý. Camera snapshot sai, token cũ, reload hoặc close khiến lệnh cũ không được commit. Cancellation event được kiểm tra giữa các chunk. Kết quả **và lỗi** đến muộn không thay đổi mask/gesture/error của dataset mới. HU và mask không vào browser state; chỉ token, số bước, trạng thái và thống kê nhỏ được đồng bộ.

Lasso giữ nguyên camera và Transfer Function. Đổi preset/mode do người dùng vẫn tuân theo quy tắc M07. Reset Clipping giữ camera, preset, màu/độ đục và rendering mode; nạp dataset mới xóa mask/history và reset hình ảnh theo quy tắc hiện có.

## Kiểm tra và benchmark

```bash
.venv/bin/python -m unittest discover -s tests -q

NODE_PATH=/tmp/medical-viewer-browser/node_modules \
CHROME_BIN=/usr/bin/google-chrome M11_UI=1 \
M10_SCREENSHOTS=/tmp/m11-screenshots \
node scripts/check_m10_ui.cjs

.venv/bin/python scripts/benchmark_freeform_clipping.py \
  --shape 569 512 512 --output /tmp/m11-benchmark.json
```

Nếu chưa có công cụ browser: `npm install --prefix /tmp/medical-viewer-browser playwright`. Script dùng CT tổng hợp và tự đóng server/dọn fixture; không dùng ảnh bệnh nhân trong `data/`.

Các kiểm tra Python bao gồm polygon lõm/tự giao/biên, DPI, nonzero extent, oracle `WorldToDisplay` cho camera oblique/perspective/parallel, phía sau camera/near–far, delta cộng dồn qua nhiều góc, nhánh Undo/Redo, giới hạn byte/bước, lỗi cấp phát, weakref buffer, ảnh GPU Composite/MIP, SHA/HU/input/camera/Transfer Function, worker responsive và kết quả/lỗi cũ sau reload/close.

Benchmark đã chạy trên volume tổng hợp **569×512×512 = 149159936 voxel**. Ba đường bao 128 điểm, ba góc nhìn, có theo dõi cấp phát bằng tracemalloc:

| Chỉ số | Kết quả |
| --- | ---: |
| HU gốc | 596639744 byte |
| Mask dense | 149159936 byte |
| Peak scratch tạo delta | 60652734 byte |
| Lịch sử nén sau 3 lần cắt | 931990 byte |
| Tạo delta, ba lần | 8,701 / 8,327 / 7,675 giây |
| Commit | 0,143 / 0,051 / 0,051 giây |
| Undo / Redo | 0,051 / 0,050 giây |
| Peak RSS process | 999055360 byte |

Trước tối ưu bảng cạnh, cùng phép đo mất khoảng 12,7–13,1 giây/lần. Số đo trên chỉ gồm CPU projection/mask/history; chưa tính upload texture GPU hoặc transport/browser. Máy dev còn chạy các kiểm tra khác; đây không phải SLA hoặc benchmark FPS. Với volume cỡ này người dùng vẫn cần chờ vài giây; UI xử lý bất đồng bộ. Hash HU giữ nguyên, Reset giải phóng mask dense. Geometry/history/ảnh GPU được kiểm tra độc lập với benchmark này.

Gate hiện tại: **146 test Python đạt**; kiểm tra Chrome DPR=2 đã qua các nét vẽ, preview không render GPU, Remove Inside/Outside, nhiều góc, pixel Undo/Redo Composite/MIP, Reset và hủy bằng Esc/resize. Test bộ nhớ có cả trường hợp mask đã được render vào cache GPU.

Lượt bổ sung với `--render` trên cùng volume, render/readback **192×192**: tạo delta 9,660 / 8,696 / 8,233 giây; Composite sau mỗi lần cắt 0,145 / 0,089 / 0,101 giây; MIP 0,252 / 0,107 / 0,138 giây. Undo/Redo 0,059 / 0,053 giây, peak RSS process 1007820800 byte. Hash HU giữ nguyên và Reset giải phóng mask sau khi đã render GPU. RSS không bao gồm VRAM dành riêng và đây không phải số FPS của viewport toàn màn hình.

Mutation có mục tiêu phát hiện **13/13** biến thể: đảo Y top-left, đảo Remove Inside/Outside, bỏ near/far validity, tính lại voxel đã ẩn, sai biên polygon, sai thứ tự bit, bỏ hình học ảnh, không gắn GPU mask, giữ cache mask sau Reset, giữ nhánh Redo cũ, bỏ giới hạn byte, commit worker cũ và cho đổi camera lúc đang xử lý. Đây là kiểm tra thủ công theo lỗi cụ thể của Python, không phải mutation score toàn bộ dự án.
