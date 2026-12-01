# Visualization

Giao diện chính dùng MPR M05, MIP M06 và Volume Rendering M07. M03/M04 bên dưới mô tả pipeline và hành vi nền tảng được tái sử dụng.

## M03 — 2D Slice Visualization

Pipeline (Window/Level có thể điều chỉnh từ M04):

```text
DatasetController.vtk_image (dùng chung từ M02)
→ vtkImageSliceMapper (orientation K/Z, slice number được chọn)
→ vtkImageSlice (Window/Level mặc định 400/40, nearest interpolation)
→ vtkRenderer (camera parallel)
→ vtkRenderWindow (offscreen)
→ VtkRemoteView
→ ảnh render trong browser
```

`SetInputData` gắn trực tiếp ảnh M02; không DeepCopy hay tạo thêm một volume HU. Mapper và actor được tái sử dụng khi đổi dataset; renderer chỉ giữ một image prop. Tài liệu API: [vtkImageSliceMapper](https://vtk.org/doc/nightly/html/classvtkImageSliceMapper.html).

### Mặt phẳng và hình học

M03 hiển thị mặt phẳng K gốc của chuỗi CT Axial. Slice index là tọa độ IJK của VTK; UI hiển thị bộ đếm 1-based. Với acquisition oblique, camera đi theo hướng của mặt phẳng gốc; chưa reslice sang mặt phẳng Axial giải phẫu LPS cố định.

`SliceFacesCamera` và `SliceAtFocalPoint` được tắt để mapper dùng chính slice number do slider/controller chọn. Khoảng slice được lấy từ extent của input, clamp ở cả hai đầu. Nạp ảnh mới mặc định chọn `(slice_min + slice_max) // 2`.

Camera dùng parallel projection. Focal point là tâm vật lý của lát đang chọn; camera nằm ở phía âm của pháp tuyến và nhìn theo hướng tăng K. View-up là âm của hướng tăng hàng. Với acquisition Axial LPS thông thường, anterior ở phía trên và phía trái bệnh nhân nằm bên phải màn hình.

Fit dựa trên kích thước pixel, spacing và tỷ lệ viewport, có margin 5%. Khi đổi lát, position và focal point cùng dịch theo pháp tuyến với khoảng cách vật lý giữa hai lát, giữ nguyên zoom và pan. Reset Camera chỉ reset khung nhìn của lát hiện tại. Sau khi thay đổi kích thước viewport, có thể bấm Reset Camera để fit lại.

### Interaction và state

`SliceController` sở hữu điều phối giữa slider state, mapper, camera và yêu cầu gửi remote frame. Slider và wheel cùng đi qua `set_slice`; thay đổi chỉ số thực sự sẽ yêu cầu frame mới. Khi đang nạp dữ liệu, các control và wheel được bỏ qua.

`vtkInteractorStyleImage` ở chế độ Image2D:

- Wheel forward/backward thay đổi slice, thay cho wheel dolly mặc định.
- Chuột trái được ánh xạ sang pan của chuột giữa, giữ nguyên Window/Level.
- Chuột phải giữ thao tác dolly/zoom 2D mặc định.
- EndInteraction đồng bộ phần trăm zoom lên UI.

M03 ban đầu dùng window 400, level 40 cố định. M04 bổ sung control Window/Level bên dưới; scalar HU của input vẫn không đổi.

State nhỏ trên browser gồm `slice_ready`, `slice_min`, `slice_max`, `slice_index`, `slice_zoom_percent`. VTK image, renderer, camera và actor chỉ tồn tại ở Python.

### Remote rendering và vòng đời

`VtkRemoteView` nhận render window của scene. Remote view cập nhật bằng `update()` khi chọn lát hoặc dùng nút camera; các tương tác chuột đi qua protocol VTK của Trame. Ảnh được render trên server và truyền tới browser, theo [Trame VtkRemoteView](https://trame.readthedocs.io/en/latest/trame.widgets.vtk.html).

Scene được khởi tạo và render trên thread của ứng dụng; đọc DICOM và chuyển NumPy/VTK tiếp tục chạy ở worker thread. Interactor được initialize khi server ready, không chạy event loop VTK riêng. Shutdown đóng interactor, bỏ observer, dọn props và finalize render window; `close()` gọi lặp lại an toàn.

`DatasetController` nhận callback `on_loaded`; mỗi lần nạp thành công đều thông báo ảnh VTK mới, kể cả metadata không thay đổi. `app.py` nối callback tới `SliceController.set_image`, đồng thời quản lý scene và remote view.

### Bằng chứng kiểm tra

- Các test dùng stack HU tổng hợp, kiểm tra ảnh offscreen thực tế đổi từ đen sang xám/trắng theo lát. Sau render, scalar HU gốc vẫn giữ nguyên.
- Kiểm tra camera axial/oblique, viewport fit, pan/zoom khi đổi lát, clamp, native wheel, native left/right drag và state/remote-frame callback của slider.
- Test ứng dụng xác minh nạp lại cùng series vẫn gắn ảnh VTK mới vào pipeline, tránh phụ thuộc việc metadata có thay đổi hay không.
- Browser thực tế đã nạp phantom 9 lát; dùng slider đổi từ lát 5 sang 6, wheel tăng sang 7 với zoom giữ 100%, nút Phóng to đưa zoom lên 120%, reset về 100%, và kéo trái làm dịch chuyển ảnh.
- Bộ local 569 lát được render ở index 0, 284 và 568 trên `vtkEGLRenderWindow`; số pixel sáng lần lượt 103369, 86844 và 4152 trong ảnh 512×512. Mapper vẫn dùng chung buffer HU với M02.
- Kiểm tra mutation có mục tiêu trong bản sao source tạm: 16/16 biến thể bị test phát hiện, gồm sai plane/slice/clamp, window/level, projection/view-up, dịch camera, hướng wheel, đổi W/L thay vì pan, stale zoom, thiếu frame từ slider, bỏ callback nạp và copy volume. Đây không phải điểm số mutation cho toàn bộ source.

## M04 — Window/Level

`presets/window_level.py` chứa bốn preset và mặc định Soft Tissue 400/40 HU. `visualization/window_level.py` chuẩn hóa đầu vào hữu hạn, làm tròn theo bước slider và clamp WW vào [1, 10000], WL vào [-5000, 5000]. Các khoảng này chỉ giới hạn control hiển thị.

`SliceViewer.set_window_level()` chỉ cập nhật `vtkImageProperty.ColorWindow/ColorLevel`. Input, scalar HU, hình học và camera không bị thay đổi. Nạp input mới reset WW/WL; đổi lát giữ WW/WL.

`SliceController` đồng bộ `window_width`, `window_level`, `window_level_preset` và yêu cầu frame khi cặp giá trị thực sự đổi. Đầu vào lỗi, thao tác trước khi nạp hoặc trong khi nạp sẽ khôi phục state hợp lệ. Preset khớp đúng được hiển thị theo tên, còn lại là Tùy chỉnh. Reset WW/WL độc lập với Reset Camera.

Chế độ `slice_mouse_mode` chọn pan hoặc WW/WL cho chuột trái. Interaction dùng `StartWindowLevelEvent`/`WindowLevelEvent` của [vtkInteractorStyleImage](https://vtk.org/doc/nightly/html/classvtkInteractorStyleImage.html), chuyển độ dịch từng sự kiện sang 4 HU/pixel cho WW và 2 HU/pixel cho WL. Callback đi qua cùng controller với slider nên cùng validation, clamp và đồng bộ. Binding được giữ từ lúc nhấn đến lúc thả chuột, kể cả khi đổi chế độ giữa thao tác. Chuột giữa/phải và cuộn giữ binding M03. Sự kiện reset WW/WL của VTK (phím R) cũng đi qua controller.

Kiểm thử trong `test_window_level.py` kiểm tra state → actor, preset, reset, biên, NaN/Inf/giá trị sai, khóa lúc nạp, không tạo frame trùng và tương tác VTK thực. Ảnh tổng hợp có HU 40 ở lát giữa được capture offscreen: WW/WL 400/40, 400/140, 800/140 lần lượt tạo mức xám khoảng 127.5, 63.75, 95.625. Scalar HU trước/sau bằng nhau hoàn toàn. `test_slice_app.py` kiểm tra nối preset và mouse binding vào ứng dụng thật cùng reset khi nạp lại DICOM.

Bằng chứng M04: toàn bộ 75 test đạt; trình duyệt với CT tổng hợp xác minh Brain 80/40, Bone 2000/500, Soft Tissue 400/40, CTA 700/200, hai slider chuyển sang Tùy chỉnh, kéo chuột từ 400/40 thành 520/80 và reset về 400/40. Không dùng dữ liệu bệnh nhân.

Kiểm tra mutation có mục tiêu trong bản sao source tạm phát hiện 10/10 biến thể: sai preset Brain, cho phép WW bằng 0, sai biên trên WL, nhận NaN/Inf, bỏ áp dụng WW hoặc WL, giữ WW/WL cũ khi đổi dataset, cho phép chỉnh lúc đang nạp, đảo chiều kéo ngang hoặc dọc. Đây không phải điểm số mutation toàn bộ source. Chạy các test async/thread và server HTTP ngoài sandbox vì event loop có thể treo trong sandbox; test offscreen VTK dùng EGL khi không có X server.

## M05 — Multiplanar Reconstruction

`MprViewer` tạo ba `SliceViewer(scene, plane=...)`. Chế độ acquisition gốc vẫn dùng `vtkImageSliceMapper`; chế độ giải phẫu thay mapper bằng [vtkImageResliceMapper](https://vtk.org/doc/nightly/html/classvtkImageResliceMapper.html) với `vtkPlane` trong world LPS. Actor, window/level, zoom và vòng đời scene được tái sử dụng. Cả ba mapper gắn trực tiếp cùng `DatasetController.vtk_image`; nội suy tuyến tính chỉ phục vụ ảnh 2D.

| Khung | Pháp tuyến LPS | Hướng nhìn camera | View-up | Hướng trên/dưới/trái/phải |
| --- | --- | --- | --- | --- |
| Axial | +Z | +Z, từ inferior | -Y | A/P/R/L |
| Coronal | +Y | +Y, từ anterior | +Z | S/I/R/L |
| Sagittal | +X | -X, từ bên trái bệnh nhân | +Z | S/I/A/P |

Camera song song fit theo kích thước vật lý bounding box và viewport. Thay vị trí mặt phẳng chỉ tịnh tiến camera theo pháp tuyến, giữ pan/zoom. Reset camera chỉ fit lại khung tương ứng. `SliceFacesCamera` và `SliceAtFocalPoint` tắt để pan camera không làm đổi mặt phẳng.

Một điểm LPS liên tục trong `MprViewer` là nguồn vị trí duy nhất. Mỗi plane nhận cùng origin; pháp tuyến khác nhau tạo ba mặt phẳng giải phẫu qua điểm đó. Crosshair gồm hai `vtkLineSource` ở tọa độ LPS, render overlay bằng `vtkPolyDataMapper2D` với world coordinate transform để đường giao đi cùng ảnh khi pan/zoom mà không z-fight. Màu thể hiện mặt phẳng còn lại: Axial xanh dương, Coronal xanh lá, Sagittal đỏ.

Chọn crosshair chuyển display ray qua `DisplayToWorld`, rồi giao với plane hiện tại. Click/drag ngoài voxel extent được bỏ qua. API đặt điểm tùy ý clamp qua chỉ số voxel liên tục; slider/cuộn chỉ đổi một trục LPS và clamp đoạn thẳng qua crosshair với parallelepiped dữ liệu thật. Giới hạn này được tính bằng `PhysicalToIndexMatrix`, tránh đi vào vùng rỗng ở góc bounding box của volume oblique. Bước cuộn dọc trục thế giới `a` là `1 / ||PhysicalToIndexMatrix[:3, a]||` mm. Slider dùng vị trí mm liên tục, không làm tròn về chỉ số lát.

`MprController` kế thừa điều phối WW/WL/preset từ `SliceController`, đồng bộ property sang cả ba actor và phát frame cho ba remote view. State chỉ chứa tọa độ LPS, giới hạn slider, zoom và giá trị WW/WL. Giá trị `slice_index` cũ là readout làm tròn của Axial; echo state của readout này không được snap ngược lại vị trí LPS. Trước khi nạp/đang nạp, thao tác không thay đổi vị trí hoặc WW/WL. Nạp thành công reset điểm giao/camera/WW-WL; nạp lỗi giữ input hiện tại.

Kiểm thử M05 trong `test_mpr.py` dùng volume có origin khác 0, spacing `(2, 1.5, 0.8)` và xoay 30° quanh Y. HU tổng hợp là trường tuyến tính `2L + 3P + 4S`; pixel ảnh render ở các điểm vật lý độc lập phải khớp HU nội suy trên cả ba mặt phẳng. Test đồng thời kiểm tra hướng nhìn/up, input identity, HU không đổi, điểm giao và đường crosshair nằm đúng mặt phẳng, màu crosshair, chọn điểm theo pixel độc lập với hàm picking, clamp oblique, camera độc lập, đồng bộ WW/WL, khóa lúc nạp và reset khi thay dataset. Test tích hợp ứng dụng xác minh ba input/remote view và thao tác native sau nạp DICOM.

Bằng chứng bản cuối M05: **84/84 test đạt**, gồm toàn bộ hồi quy M00–M04. Trình duyệt kiểm tra volume oblique tổng hợp 33 × 64 × 64, slider Coronal, preset Brain, zoom/reset riêng, kéo WW/WL trong Coronal, click/drag crosshair ở Sagittal và cuộn Coronal. Tại điểm chọn trên Sagittal, L giữ nguyên còn P/S đổi đồng thời trong hai khung kia. Viewport 1440 px hiển thị ba khung cùng hàng; viewport 720 px xếp dọc và không tràn ngang. Không dùng dữ liệu bệnh nhân.

Mutation có mục tiêu trong bản sao source tạm phát hiện **14/14** biến thể: sai trục Coronal, đảo camera Sagittal, lật Coronal, copy input, stale plane origin, sai điểm đầu crosshair, tráo screen x/y khi picking, clamp theo AABB thay volume oblique, stale WW/WL ở khung phụ, sai bước cuộn, snap điểm liên tục, cho chỉnh lúc nạp, reset tất cả camera và thiếu frame sau đổi vị trí. Đây là kiểm tra có mục tiêu, không phải điểm số toàn bộ source. Biến thể tráo screen x/y ban đầu sống sót; đã bổ sung đối chiếu vị trí click bằng vector phải/lên của mặt phẳng độc lập với hàm picking rồi chạy lại đủ 14 biến thể.

## M06 — Maximum Intensity Projection

`MipViewer` kế thừa `SliceViewer`; ba viewer trong `MprViewer` hiện dùng subclass này. Mapper, actor, input HU, crosshair và camera không được tạo lại khi đổi chế độ. [vtkImageResliceMapper](https://vtk.org/doc/nightly/html/classvtkImageResliceMapper.html) dùng `SlabType=Max`, sample factor 2 và ba cấu hình:

- `slice`: slab thickness 0, plane origin tại điểm LPS, giữ border như M05.
- `slab_mip`: slab thickness đúng số mm đã chọn, đối xứng qua mặt phẳng crosshair. Border tắt để không kéo dài voxel biên ra ngoài extent thật.
- `full_mip`: origin theo trục pháp tuyến là trung điểm physical bounds, thickness là chiều dài bounds theo trục đó. Hai tọa độ trong mặt phẳng không đổi hướng tia. Lattice lấy mẫu toàn volume được neo vào volume, tránh cắt mất nửa volume hoặc thay cực đại khi crosshair dịch đến mép.

Crosshair vẫn render ở điểm LPS tham chiếu. Camera song song và ray picking từ M05 tiếp tục dùng mặt phẳng tham chiếu; full projection không suy ra chiều sâu tại voxel sáng nhất. MIP thực hiện trên scalar HU rồi mới color-map theo M04; nền ngoài volume không tham gia max của các mẫu hợp lệ, kể cả khi toàn HU âm. Full MIP mở rộng footprint vượt mặt phẳng tham chiếu trên volume oblique khi các tia ở đó vẫn cắt qua volume.

Test slab 2 mm với spacing lát 2 mm đã phát hiện đường tối ưu của VTK 9.7.2 có thể chọn nearest-neighbour từ grid output 2D, trong khi mẫu ở giữa slab nằm tại chỉ số voxel fractional. MIP tắt `ImageReslice.Optimization` để buộc nội suy tuyến tính đúng tại mọi mẫu; Slice giữ đường tối ưu ban đầu. Các phần tương ứng trong [vtkImageReslice source](https://github.com/Kitware/VTK/blob/v9.7.0/Imaging/Core/vtkImageReslice.cxx) gồm lựa chọn permutation/nearest optimization và vòng lặp slab sampling.

`MprController` quan sát `projection_mode`/`slab_thickness_mm`, chuẩn hóa mode và số mm hữu hạn, clamp độ dày vào [0.1, chiều lớn nhất LPS làm tròn lên 0.1], rồi áp dụng cho cả ba viewer và yêu cầu frame. Chỉnh độ dày dùng bước 0.1 mm. Lỗi/busy/no-data khôi phục state hợp lệ; cài đặt trùng không yêu cầu frame mới. Nạp thành công reset về Slice và `min(10 mm, slab_max_mm)`; giữ metadata/voxel và vòng đời nạp của M01–M05.

Kiểm thử M06 trong `test_mip.py` đọc scalar HU 2D sau render từ `mapper.GetImageReslice().GetOutput()`, trước color mapping. Volume aligned 9 × 11 × 13 có spacing (2, 1.5, 0.8), origin khác 0, toàn HU âm và các cực đại khác nhau ở đầu/cuối stack được so với NumPy max theo ba trục. Slab tại tâm và hai đầu đối chiếu max nội suy trên khoảng mm đúng, gồm các đầu khoảng fractional. Volume oblique có trường HU tuyến tính theo LPS kiểm tra slab 3.7 mm và full MIP với oracle ray/volume intersection độc lập. Sai số grid VTK khoảng 8e-6 voxel được xét riêng; max oblique kiểm tra trong cận sai số lấy mẫu dọc tia, không tuyên bố cực đại liên tục chính xác tại mọi điểm biên. Test còn kiểm tra HU không đổi, full MIP độc lập độ sâu, Slice khôi phục đúng, camera/WW-WL/LPS giữ nguyên và thao tác controller. Test ứng dụng nạp DICOM kiểm tra mode/thickness ba mapper và reset khi nạp lại.

Bằng chứng M06: **92/92 test đạt**, gồm toàn bộ hồi quy M00–M05. Trình duyệt với CT oblique tổng hợp 33 × 64 × 64 xác minh Full MIP trên ba khung, đổi độ sâu tham chiếu, Thin Slab 10.1 mm, preset CTA, click crosshair Sagittal, cuộn/zoom/reset Coronal, chuyển về Slice và giữ lại độ dày/preset/LPS khi trở lại Thin Slab. Không dùng dữ liệu bệnh nhân.

Mutation có mục tiêu trong bản sao source tạm phát hiện **12/12** biến thể: min/mean thay max, full projection chạy theo crosshair, full slab chỉ phủ nửa volume, sai đơn vị hoặc bỏ qua độ dày, bật fast path sai nội suy, kéo dài border ngoài volume oblique, Slice vẫn giữ slab dày, stale mode ở khung phụ, cho chỉnh khi busy và thiếu frame sau đổi mode. Chạy cả kiểm thử MIP và MPR cho từng biến thể; đây không phải điểm số mutation toàn bộ source.


## M07 — Volume Rendering

```text
DatasetController.vtk_image (cùng đối tượng M02 với ba khung MPR)
→ vtkGPUVolumeRayCastMapper (Composite / MaximumIntensity)
→ vtkVolume + vtkVolumeProperty
  ← vtkColorTransferFunction (HU → RGB)
  ← vtkPiecewiseFunction (HU → opacity)
→ vtkRenderer (camera phối cảnh, LPS)
→ vtkRenderWindow (OpenGL/EGL)
→ VtkRemoteView (ref volume_view)
→ frame trong browser
```

Mapper dùng trực tiếp `SetInputData(image)`, giữ origin/spacing/direction. Actor có physical bounds của input. Nội suy tuyến tính, sample distance ban đầu bằng nửa spacing nhỏ nhất, auto-adjust sample distance bật cho GPU. Opacity unit distance cố định 1 mm. Không DeepCopy, normalize HU, segmentation hoặc surface extraction.

`presets/volume.py` định nghĩa các nút transfer function cho Bone, Soft Tissue, CTA. Mặc định Bone/Composite, RGB multiplier (1,1,1), opacity multiplier 1, Shading bật. Màu mỗi nút nhân theo kênh RGB, độ đục nhân hệ số chung, clamp [0,1]. Đầu vào không hữu hạn hoặc sai mode/preset/bool bị từ chối trước khi thay thuộc tính. Preset là cấu hình hiển thị của ứng dụng.

Composite dùng alpha compositing. MIP 3D dùng `SetBlendModeToMaximumIntensity`: cực đại HU dọc tia rồi áp dụng transfer function; camera 3D xoay được. MIP tắt Shading hiệu lực và khóa switch, giữ lựa chọn để khôi phục khi về Composite. Shading Composite dùng ambient 0.15, diffuse 0.8, specular 0.25, power 20.

Camera reset về tâm physical bounds, hướng chéo trong LPS và view-up Superior, fit theo viewport hiện tại. Tương tác dùng `vtkInteractorStyleTrackballCamera`; chuột trái chọn Rotate/Pan/Zoom, giữa pan, phải/cuộn dolly. EndInteraction đồng bộ phần trăm zoom. R reset camera 3D (khung 2D giữ reset WW/WL); cả bốn khung chặn CharEvent thoát native E/Q và phím đổi hướng camera ngoài control của ứng dụng. Test tái hiện Enter web có keycode `e`/keysym `Enter` để phòng server đóng khi dùng control bàn phím.

Preset mới khôi phục RGB/opacity/Shading, giữ camera và blend mode. Reset Camera giữ transfer function. Nạp mới reset cấu hình 3D/camera; nạp lỗi giữ input hiện tại. `volume_*` state độc lập với WW/WL/preset/LPS của MPR. Control 3D chỉ cập nhật remote view 3D; MPR cập nhật ba khung 2D.

`test_volume_rendering.py` dùng phantom HU 32 × 40 × 48, spacing bất đẳng hướng, origin khác 0 và quay 0.3 rad. Test đối chiếu transfer function tại HU cụ thể, input identity/bounds/single prop, camera, lỗi/clamp, pixel GPU đổi theo màu/opacity/Shading/blend, opacity 0 cho nền đen ở hai mode và HU không đổi. Sự kiện VTK thật kiểm tra rotate/pan/zoom/wheel/R, công cụ chuột trái, state, busy/no-data và nạp lại. Test ứng dụng kiểm tra bốn remote view và input MPR/3D cùng đối tượng.

Bằng chứng M07: **103/103 test đạt**, gồm hồi quy M00–M06 và 11 test mới. Trình duyệt nạp CT tổng hợp oblique, render bốn khung, chọn Bone/Soft Tissue/CTA, chỉnh Shading, opacity 0, RGB, Composite/MIP 3D, Pan/Zoom/Rotate và Reset Camera. Bố cục rộng hai cột, hẹp xếp dọc; không dùng dữ liệu bệnh nhân. Chưa benchmark volume lớn hoặc GPU khác.

Mutation có mục tiêu trên bản sao package tạm: **15/15** biến thể bị phát hiện: bỏ hệ số màu/opacity, dịch trục HU, sai blend Composite/MIP, Shading trong MIP, copy input, sai opacity unit mm, reset sai hướng, pan thành rotate, bật phím thoát native, chấp nhận chỉnh khi busy, thiếu frame, preset giữ opacity tùy chỉnh và bật lại phím thoát trong MPR. Baseline các suite Volume/MPR đạt trước mutation; phạm vi này không phải điểm mutation toàn bộ source.

## M08 — Clipping Plane

`ClippingManager` sử dụng một `vtkPlane` với origin tại tâm physical bounds, thay tọa độ theo trục được chọn. Normal là (0,0,1), (0,1,0), (1,0,0) theo Axial/Coronal/Sagittal LPS, hoặc vector đối khi Invert. GPU mapper giữ half-space có signed distance không âm, dùng cùng clipping cho Composite/MIP. Bounds là hộp bao vật lý; dữ liệu oblique vẫn giữ footprint gốc.

Control bật/tắt, hướng, slider mm, Invert và Reset dùng `clip_*` state. Kéo trái trong chế độ Clip cập nhật liên tục, lên tăng tọa độ, xuống giảm; delta mm bằng delta pixel nhân độ dài bounds chia chiều cao render window. Camera và transfer function không đổi. Đây là thao tác kéo điều chỉnh vị trí trong viewport, chưa có widget tay nắm hoặc xoay mặt phẳng xiên.

Kiểm thử dùng ảnh tổng hợp oblique từ M07: signed distance/pháp tuyến/origin ba hướng, invert/clamp/reset, từ chối đầu vào sai, reset khi thay dataset; pixel GPU trong Composite và MIP, giữ input/HU/camera/transfer functions; native drag và state/busy. Trình duyệt xác minh bật, kéo Axial đồng bộ slider, Invert, slider, đổi Coronal, MIP và Reset. Không dùng dữ liệu bệnh nhân.

Gate M08: **107/107 test đạt**. Mutation trên bản sao source tạm phát hiện **8/8** biến thể: sai trục Axial, bỏ Invert, bỏ vị trí origin, không gắn plane, tắt vẫn giữ plane, đảo dấu drag, reset vẫn bật và cho chỉnh lúc busy. Baseline clipping đạt trước mutation; đây là kiểm tra có mục tiêu.
