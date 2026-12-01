"""Dataset selection and concise reconstruction metadata."""

from trame.widgets import html, vuetify3


def build_settings_panel(*, scan_callback, load_callback) -> None:
    html.H2("Nạp dữ liệu DICOM", classes="text-h6 mb-4")
    vuetify3.VTextField(
        label="Thư mục DICOM", v_model=("dataset_directory",),
        disabled=("dataset_busy",), variant="outlined", hide_details="auto",
    )
    vuetify3.VBtn(
        "Quét thư mục", click=scan_callback, disabled=("dataset_busy",),
        variant="tonal", classes="my-4",
    )
    html.P(
        "Tìm thấy {{ scan_info.series_count }} series.",
        v_if="scan_info", classes="text-body-2 mb-3", role="status",
    )
    vuetify3.VSelect(
        label="Series DICOM", v_model=("selected_series_uid",),
        items=("series_options",), item_title="title", item_value="value",
        disabled=("dataset_busy || !series_options.length",),
        variant="outlined", hide_details="auto", clearable=True,
    )
    html.P(
        "Series UID: {{ selected_series_uid }}", v_if="selected_series_uid",
        classes="text-caption mt-2", style="overflow-wrap: anywhere;",
    )
    vuetify3.VBtn(
        "Nạp series", click=load_callback,
        disabled=("dataset_busy || !selected_series_uid",),
        loading=("dataset_busy",), color="primary", classes="my-4",
    )
    vuetify3.VAlert(
        "{{ scan_warning }}", v_if="scan_warning", type="warning",
        variant="tonal", classes="mb-4",
    )
    vuetify3.VAlert(
        "{{ dataset_error }}", v_if="dataset_error", type="error",
        variant="tonal", classes="mb-4", role="alert",
    )
    html.P(
        "Chưa nạp dữ liệu DICOM.", v_if="!volume_info",
        classes="text-body-1 text-medium-emphasis",
    )
    with html.Div(v_if="volume_info", role="status"):
        html.H2("Volume đã nạp", classes="text-h6 mb-2")
        html.P("{{ volume_info.label }}", classes="mb-3")
        with html.Dl(classes="text-body-2"):
            html.Dt("Kích thước (lát × hàng × cột)")
            html.Dd("{{ volume_info.shape.join(' × ') }}", classes="mb-2")
            html.Dt("Spacing (mm, theo thứ tự trục mảng)")
            html.Dd("{{ volume_info.spacing.join(' × ') }}", classes="mb-2")
            html.Dt("Origin (LPS, mm)")
            html.Dd("{{ volume_info.origin.join(', ') }}", classes="mb-2")
            html.Dt("Khoảng giá trị HU")
            html.Dd("{{ volume_info.hu_range.join(' → ') }}", classes="mb-2")
        html.P("Volume đã nạp thành công.", classes="text-body-2 mt-3")
