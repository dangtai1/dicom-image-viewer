"""Application shell with dataset loading and future viewer panels."""

from trame.ui.vuetify3 import VAppLayout
from trame.widgets import html, vuetify3
from trame_server.core import Server

from medical_viewer.ui.panels.settings_panel import build_settings_panel
from medical_viewer.ui.panels.mpr_panel import build_mpr_panel


def build_layout(server: Server, *, scan_callback, load_callback, mpr, controller,
                 volume_renderer, volume_controller):
    with VAppLayout(server) as layout:
        with vuetify3.VAppBar(color="primary", flat=True):
            vuetify3.VAppBarTitle("{{ app_title }}")

        with vuetify3.VMain():
            with vuetify3.VContainer(fluid=True, classes="pa-4"):
                with vuetify3.VRow():
                    with vuetify3.VCol(cols=12, lg=3):
                        with vuetify3.VCard(variant="outlined"):
                            with vuetify3.VCardText(classes="pa-4"):
                                html.H1("{{ app_title }}", classes="text-h5 mb-3")
                                html.P("{{ startup_message }}", role="status", classes="text-body-2 mb-4")
                                build_settings_panel(scan_callback=scan_callback, load_callback=load_callback)
                    with vuetify3.VCol(cols=12, lg=9):
                        remote_views = build_mpr_panel(mpr, controller, volume_renderer, volume_controller)

    return layout, remote_views
