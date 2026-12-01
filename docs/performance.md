# M09 — Phase 1 integration and performance

> Báo cáo M09 bên dưới ghi lại milestone cũ. Clipping hiện tại đã được thay bằng Freeform M11; xem [benchmark mask M11](freeform-clipping.md).

Đo ngày 2026-12-01 trên Intel Core i7-1260P (16 logical CPU), Intel Iris Xe/Mesa EGL. Bộ CT local 569 × 512 × 512, HU float32 569 MiB. Báo cáo chỉ giữ thống kê, không lưu UID, đường dẫn nguồn hoặc ảnh bệnh nhân.

## Phạm vi tích hợp

Sáu nhóm kỹ thuật M03–M08: Slice 2D, Window/Level, MPR LPS, MIP (Full/Thin Slab), Volume Rendering (Composite/MIP 3D), Clipping. Hành trình tích hợp nạp DICOM → chuyển mode/preset → cuộn crosshair → clipping → nạp lại → đóng app. Kiểm tra chia sẻ input, reset trạng thái, camera/HU giữ nguyên theo chức năng, frame chỉ gửi tới nhóm khung liên quan và không gửi frame cho cài đặt trùng. Các test dữ liệu trước đó kiểm tra đổi series, lỗi nạp và giữ volume cũ.

## Sửa lỗi và tối ưu

- Đóng app ngắt input các pipeline, bỏ owner dataset và cache mapper 3D. Buffer cũ được thu hồi sau thay dataset; buffer hiện tại được thu hồi khi đóng dù app còn được giữ tham chiếu. Close idempotent; worker hoàn tất sau close không được gắn dữ liệu trở lại. Không sửa HU để ép giải phóng bộ nhớ.
- Cài đặt 3D trùng giá trị giữ nguyên transfer function, tránh vô hiệu hóa tài nguyên render.
- Full MIP dùng origin cố định tại tâm physical bounds ngay cả khi cập nhật crosshair. Loại bỏ thay đổi plane tạm thời trong pipeline Slice/MIP. Kiểm thử pixel/HU và geometry tiếp tục đạt.

Cùng lệnh benchmark, trung vị Full MIP khi di chuyển crosshair giảm từ **2319.6 ms** xuống **8.83 ms**. Đây là tái sử dụng ảnh chiếu toàn volume đã tính; không làm phép cực đại lần đầu nhanh tương ứng. Số đo trước/sau là hai lượt riêng, không phải thử nghiệm cô lập nhiễu hệ thống.

## Benchmark server

512 × 512 pixel mỗi khung, 10 action/frame mỗi mode sau một frame làm nóng, ba lần nạp dataset trong cùng tiến trình. Slice/Full/Thin Slab đo cập nhật WW và vị trí Axial, render cả ba scene MPR. 3D đo xoay camera 3° và render một scene. FPS bằng số frame chia tổng wall time. Không bao gồm mã hóa, websocket hoặc browser. Không so trực tiếp FPS server với FPS client.

| Mode | Frame đầu (s) | Median (ms) | P95 (ms) | FPS server | CPU % một core | GPU render busy % |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| slice | 0.057 | 8.89 | 12.45 | 108.37 | 141.4 | 10.2 |
| full_mip | 3.992 | 8.83 | 11.09 | 110.13 | 119.1 | 9.0 |
| slab_mip | 0.092 | 52.31 | 56.64 | 19.23 | 830.8 | 1.7 |
| composite | 0.739 | 129.04 | 149.37 | 7.69 | 2.3 | 92.6 |
| mip | 0.121 | 77.93 | 119.04 | 11.64 | 3.3 | 86.5 |

Quét: 0.236 s. Nạp + chuyển VTK ba lượt: 1.539 s, 2.433 s, 2.520 s. Không gọi đây là cold disk: OS page cache không bị xóa.
RSS ổn định sau render/reload: 799.4 MiB, 804.3 MiB, 808.0 MiB; peak 1404.9 MiB; sau close 236.7 MiB (baseline 118.4 MiB). Peak lúc thay dataset gồm buffer cũ và mới để giữ tính nguyên tử.

Intel GPU đo qua `/proc/self/fdinfo`: deduplicate theo device/client ID, lấy delta `drm-engine-render` theo thời gian wall. CPU từ process_time, 100% tương đương một core (có thể vượt 100%). Shared GPU resident memory khoảng 685 MiB khi render 3D; có lúc 1263 MiB trong lần thay dataset, trở về 692 MiB ở lượt sau. Đây là RAM chia sẻ iGPU, không phải VRAM riêng và không nên cộng thẳng với RSS. NVIDIA driver không truy cập được; không dùng NVIDIA telemetry làm số đo Intel. Counters không có trên máy khác sẽ trả null.

Ba chu kỳ và weakref cho thấy buffer HU cũ được thu hồi, không chứng minh ứng dụng không bao giờ rò rỉ. RSS vẫn chứa cache allocator/driver. Chưa chạy soak test nhiều giờ, đa client hoặc các GPU khác.

## Benchmark browser

Mở `index.html?profile=1` để hiện panel diagnostics. Bấm **Record render metrics (10 s)** rồi tương tác trong viewport. Panel ghi image-load → animation frame và pointer-down → ảnh phản hồi đầu tiên; chỉ giữ số đo trong browser, không tự gửi telemetry. FPS là số ảnh nhận trong toàn cửa sổ 10 giây, gồm thời gian nghỉ; không phải max FPS hay GPU timer. Dùng rAF làm xấp xỉ thời điểm hiển thị, không chứng minh canvas đã present lên màn hình.

Lượt thực tế trên bộ 569 lát: Composite, 12 lần kéo xoay trong khoảng 7,5 giây rồi nghỉ hết cửa sổ 10 giây; **62 ảnh / 10,0005 s = 6,20 FPS**, 12 mẫu latency, **median 140,6 ms**. Browser viewport do môi trường tự quản lý, kích thước remote frame không được ghi trong lượt này; không so định lượng với benchmark server 512px. Đây là mẫu tương tác được điều khiển bởi automation, không phải sustained drag benchmark. Xem [JSON browser](benchmark-browser.json).

## Chạy lại

```bash
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python scripts/benchmark_phase1.py data --frames 10 --cycles 3 --size 512 --output /tmp/phase1.json
.venv/bin/python -m medical_viewer --server --data-dir data
# Mở http://127.0.0.1:8080/index.html?profile=1
```

Nếu có nhiều series, truyền `--series-uid`; script không tự chọn series lớn nhất. Kích thước/frame/cycle phải dương. Chạy benchmark riêng để hạn chế tranh chấp tài nguyên. `benchmark-phase1-before.json` và `benchmark-phase1.json` lưu dữ liệu so sánh; các số hiện tại là snapshot 10 frame, chưa đủ làm SLO.

## Chiều phụ thuộc và gate

AST test kiểm tra các import nội bộ và chu trình: core chỉ phụ thuộc core; presets chỉ presets; rendering → core/presets/rendering; visualization → các lớp đó; controllers → visualization/rendering/core; UI → visualization/rendering/core/presets/config. app là composition root. Core không import VTK/Trame. Static asset diagnostics đóng gói cùng Python package.

**111 test đạt**, `pip check` không có dependency lỗi. Test mới gồm hành trình tích hợp, close khi worker đang nạp, dependency boundaries/cycles và Full MIP cache. Gate không xác nhận hiệu năng thời gian thực trên mọi thiết bị; Composite 512px khoảng 7,7 FPS và frame Full MIP đầu khoảng 4 giây còn là giới hạn cần cân nhắc.

Mutation có mục tiêu trên bản sao source: **6/6** lỗi bị phát hiện (không bỏ owner dataset, worker commit sau close, giữ cache mapper 3D, tạo lại transfer function cho cài đặt trùng, Full MIP origin chạy theo crosshair và MPR gửi dư frame 3D). Baseline integration/MIP đạt trước mutation. Một biến thể giữ mapper MPR nhưng đã ngắt input là tương đương đối với buffer HU, được loại khỏi tập; không phải điểm mutation toàn bộ source.
