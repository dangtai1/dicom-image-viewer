"""Landing page for patient IDs stored beneath the configured data root."""

from trame.widgets import html, vuetify3


def build_patient_panel(*, open_callback, refresh_callback) -> None:
    with vuetify3.VCard(variant="outlined"):
        with vuetify3.VCardText(classes="pa-6"):
            with html.Div(classes="d-flex align-center justify-space-between mb-3"):
                html.H1("Danh sách bệnh nhân", classes="text-h5")
                vuetify3.VBtn(
                    "Làm mới", click=refresh_callback, disabled=("dataset_busy",),
                    prepend_icon="mdi-refresh", variant="tonal",
                )
            html.P(
                "Mỗi thư mục dữ liệu tương ứng với một ID bệnh nhân. Nhấp đúp vào ID để mở ảnh.",
                classes="text-body-2 mb-4",
            )
            html.P(
                "{{ patient_ids.length }} bệnh nhân", classes="text-body-2 mb-3",
                role="status", __properties=["role"],
            )
            vuetify3.VAlert(
                "{{ patient_list_error }}", v_if="patient_list_error", type="error",
                variant="tonal", classes="mb-4", role="alert",
            )
            vuetify3.VAlert(
                "{{ dataset_error }}", v_if="dataset_error", type="error",
                variant="tonal", classes="mb-4", role="alert",
            )
            with html.Div(v_if="dataset_busy", role="status", __properties=["role"], classes="mb-4"):
                html.P("Đang nạp ảnh của {{ selected_patient_id }}…", classes="mb-2")
                vuetify3.VProgressLinear(indeterminate=True, color="primary")
            html.P(
                "Chưa có dữ liệu bệnh nhân. Thêm thư mục bệnh nhân vào thư mục dữ liệu rồi bấm Làm mới.",
                v_if="!patient_ids.length && !patient_list_error", classes="text-body-1 my-6",
            )
            with vuetify3.VTable(v_if="patient_ids.length", hover=True):
                with html.Thead():
                    with html.Tr():
                        html.Th("ID bệnh nhân", scope="col")
                with html.Tbody():
                    with html.Tr(
                        v_for="patient_id in patient_ids", key=("patient_id",),
                        dblclick=(open_callback, "[patient_id]"),
                        __events=[("open_with_keyboard", "keydown.enter")],
                        open_with_keyboard=(open_callback, "[patient_id]"),
                        tabindex=("dataset_busy ? -1 : 0",),
                        aria_disabled=("dataset_busy",), __properties=["aria_disabled"],
                        style="cursor: pointer;",
                    ):
                        html.Td("{{ patient_id }}", style="overflow-wrap: anywhere;")
