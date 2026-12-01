"""Optional series controls and actionable dataset feedback."""

from trame.widgets import html, vuetify3


def build_settings_panel(*, load_callback) -> None:
    vuetify3.VProgressLinear(
        v_if="dataset_busy", indeterminate=True, color="primary", classes="mb-3",
    )
    with html.Div(v_if="series_options.length > 1", classes="d-flex align-center flex-wrap ga-3 mb-4"):
        vuetify3.VSelect(
            label="Series DICOM", v_model=("selected_series_uid",),
            items=("series_options",), item_title="title", item_value="value",
            disabled=("dataset_busy || clip_busy || clip_drawing",), style="max-width: 480px;",
            variant="outlined", hide_details="auto", clearable=True,
        )
        vuetify3.VBtn(
            "Nạp series", click=load_callback,
            disabled=("dataset_busy || clip_busy || clip_drawing || !selected_series_uid",),
            loading=("dataset_busy",), color="primary",
        )
    vuetify3.VAlert(
        "{{ scan_warning }}", v_if="scan_warning", type="warning",
        variant="tonal", classes="mb-4",
    )
    vuetify3.VAlert(
        "{{ dataset_error }}", v_if="dataset_error", type="error",
        variant="tonal", classes="mb-4", role="alert",
    )
