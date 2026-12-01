# M10 — Medical Viewer UI/UX Redesign

Sau khi mở bệnh nhân, ứng dụng vào **2D Viewer / Overview**. Hai workspace dùng chung dữ liệu HU, nhưng có toolbar, camera, công cụ chuột và panel cài đặt riêng. Vùng ảnh chiếm chiều cao còn lại của cửa sổ; panel chi tiết mặc định đóng.

| Workspace | Vùng ảnh | Toolbar | Panel theo ngữ cảnh |
| --- | --- | --- | --- |
| 2D Viewer | Overview Axial / Coronal / Sagittal hoặc một khung phóng lớn | Overview, Slice / Full MIP / Thin Slab MIP, preset W/L, Pan / W/L / Crosshair | Window/Level, MIP / Slab, hướng dẫn 2D |
| 3D Viewer | Một volume lớn | Preset, Composite / MIP, Rotate / Pan / Zoom / Lasso, reset camera | Hiển thị 3D (độ đục, RGB, Shading), Freeform Clipping, hướng dẫn 3D |

Nút ở góc tiêu đề mỗi khung 2D hoặc nhấp đúp tiêu đề đổi giữa Overview và phóng lớn. Phóng lớn khung chỉ đổi bố cục; các nút kính lúp mới thay đổi zoom camera. Nút **Overview** trên toolbar luôn đưa về ba mặt phẳng.

Chuyển tab và đổi bố cục giữ input VTK, camera/pan/zoom từng khung, vị trí crosshair và lát cắt, WW/WL, preset, Slice/MIP/slab, rendering mode 3D, opacity/RGB/Shading, clipping và công cụ chuột. Mỗi workspace nhớ panel đang mở. Nạp bộ dữ liệu mới vẫn reset hình ảnh theo quy tắc của các milestone trước; không dùng chuyển tab để nạp lại dữ liệu.

## Điều phối rendering

`controllers/workspace.py` sở hữu lựa chọn workspace/bố cục và tính `visible_views`. `app.py` gửi mọi yêu cầu cập nhật từ controller MPR/volume qua cổng này:

- Trang danh sách bệnh nhân, lúc đang nạp dữ liệu và sau khi đóng ứng dụng: không cập nhật viewport.
- 2D Overview: chỉ Axial, Coronal và Sagittal.
- 2D phóng lớn: chỉ mặt phẳng đã chọn.
- 3D Viewer: chỉ volume.

Các pipeline và camera tồn tại ở Python trong suốt vòng đời dataset. Thay đổi tham số của khung đang ẩn vẫn đồng bộ vào pipeline; khi mở lại, khung nhận ảnh mới theo trạng thái hiện tại. Đổi sang cùng một workspace/bố cục không yêu cầu thêm frame.

Client chỉ mount `VtkRemoteView` cho tên có trong `visible_views` bằng `v-if`. Các container/panel dùng `v-show` để giữ trạng thái UI. Điều này ngắt interactor, image stream và ResizeObserver của component ẩn; chỉ CSS `display: none` sẽ không ngăn framework yêu cầu ảnh khi resize. Scene chỉ khởi tạo interactor khi thực sự cần hiển thị. Frame đã gửi trước lúc chuyển tab có thể hoàn tất trong quá trình chuyển; viewport ẩn không tiếp tục được yêu cầu render.

CSS nằm trong `ui/assets/workspace.css` và được đóng gói cùng package. Overview dùng ba cột trên màn hình rộng; dưới 1100 px dùng Axial bên trái và hai mặt phẳng bên phải. Panel hẹp mở đè lên ảnh khi cửa sổ dưới 700 px.

## Kiểm tra

```bash
.venv/bin/python -m unittest discover -s tests -q
```

`tests/test_workspace.py` kiểm tra render routing, Overview/phóng lớn, giữ trạng thái/camera/input, panel riêng và điều kiện busy/closed. Kiểm tra tích hợp hiện có tiếp tục xác nhận MPR và 3D dùng cùng input, không đổi HU và giải phóng tài nguyên.

Kiểm tra Chrome với dữ liệu tổng hợp (không dùng dữ liệu bệnh nhân local):

```bash
# Cài công cụ kiểm tra vào thư mục tạm nếu máy chưa có Playwright.
npm install --prefix /tmp/medical-viewer-browser playwright
NODE_PATH=/tmp/medical-viewer-browser/node_modules \
CHROME_BIN=/usr/bin/google-chrome \
M10_SCREENSHOTS=/tmp/m10-screenshots \
node scripts/check_m10_ui.cjs
```

Script tự tạo fixture, khởi động server ở cổng trống, thao tác qua giao diện rồi dừng server và dọn fixture. Nó kiểm tra tab, Overview/phóng lớn, các panel, W/L/zoom/opacity và lựa chọn clipping sau khi chuyển tab, bố cục 1440×1000 và 960×800, đồng thời đếm `StartEvent` của từng VTK render window. Trong lượt đã xác minh, chỉnh W/L ở Axial phóng lớn tăng Axial từ 13 lên 14; Coronal/Sagittal giữ 9 và volume giữ 0. Zoom 3D tăng volume từ 9 lên 10; cả ba bộ đếm 2D giữ nguyên. Đây là kiểm tra cô lập rendering, không phải benchmark FPS.

Kiểm tra mutation thủ công cho controller Python phát hiện đủ 6/6 lỗi giả lập: render khung ẩn, render trên trang danh sách, render trong lúc nạp, reset bố cục khi đổi tab, bỏ frame khi mở viewport và không đóng được panel. Không thiết lập Stryker vì phần điều phối này là Python. Wheel đã build thành công và có chứa stylesheet M10.

M11 thay plane clipping bằng lasso/mask và bổ sung lịch sử Undo/Redo; xem [Freeform Clipping](freeform-clipping.md). Bật `M11_UI=1` khi chạy script trình duyệt để thêm hành trình vẽ/Undo/Redo/Reset, đối chiếu pixel và DPR=2.
