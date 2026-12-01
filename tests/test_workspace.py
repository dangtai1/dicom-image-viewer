"""M10 workspace navigation preserves image state and renders visible views only."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

import numpy as np
from pydicom.uid import generate_uid
from trame_server.core import Server

from dicom_fixtures import write_slice
from medical_viewer.app import MedicalViewerApp
from medical_viewer.config import AppConfig


class WorkspaceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        uid = generate_uid()
        for i in range(4):
            write_slice(root / "patient-a", str(i), uid, position=(0, 0, i))
        self.app = MedicalViewerApp(AppConfig(data_dir=root), Server(client_type="vue3"))
        self.addCleanup(self.app.close)
        self.state = self.app.server.state
        self.state.ready()
        self.frames = {}
        for name, view in self.app.remote_views.items():
            self.frames[name] = view.update = Mock()

    def reset_frames(self):
        for frame in self.frames.values():
            frame.reset_mock()

    def assert_rendered(self, *names):
        self.assertEqual({name for name, frame in self.frames.items() if frame.called}, set(names))

    async def test_patient_list_has_no_rendering_and_open_starts_in_2d_overview(self):
        self.app.update_views()
        self.assert_rendered()
        await self.app.dataset.open_patient("patient-a")
        self.assertEqual(self.state.active_workspace, "2d")
        self.assertEqual(self.state.mpr_layout, "overview")
        self.assertEqual(set(self.state.visible_views), {"axial", "coronal", "sagittal"})
        self.assert_rendered("axial", "coronal", "sagittal")
        self.reset_frames()
        self.app.dataset.show_patient_browser()
        self.app.update_views()
        self.assertEqual(self.state.visible_views, [])
        self.assert_rendered()

    async def test_expanded_plane_is_the_only_render_target_and_overview_restores_all(self):
        await self.app.dataset.open_patient("patient-a")
        self.reset_frames()
        self.app.workspace.expand_plane("coronal")
        self.assertEqual(self.state.visible_views, ["coronal"])
        self.assert_rendered("coronal")
        self.reset_frames()
        self.app.slice.set_window_level(700, 150)
        self.app.slice.step_plane("axial", 1)
        self.assert_rendered("coronal")
        self.reset_frames()
        self.app.workspace.show_overview()
        self.assert_rendered("axial", "coronal", "sagittal")

    async def test_3d_is_independent_and_hidden_changes_render_only_after_reveal(self):
        await self.app.dataset.open_patient("patient-a")
        self.app.workspace.select_workspace("3d")
        self.reset_frames()
        self.app.slice.set_window_level(800, 180)
        self.assert_rendered()
        self.app.volume.zoom_in()
        self.assert_rendered("volume")
        self.reset_frames()
        self.app.workspace.select_workspace("2d")
        self.assert_rendered("axial", "coronal", "sagittal")
        self.reset_frames()
        self.app.volume.zoom_out()
        self.assert_rendered()
        self.app.workspace.select_workspace("3d")
        self.assert_rendered("volume")

    async def test_tabs_and_layout_preserve_cameras_crosshair_display_settings_and_input(self):
        await self.app.dataset.open_patient("patient-a")
        self.app.slice.zoom_plane("sagittal", 1.4)
        self.app.slice.step_plane("axial", 1)
        with self.state:
            self.state.window_level_preset = "CTA"
            self.state.projection_mode = "slab_mip"
            self.state.slab_thickness_mm = 2.5
            self.state.volume_preset = "CTA"
            self.state.volume_opacity = .42
            self.state.clip_operation = "remove_outside"
        self.app.workspace.select_workspace("3d")
        with self.state:
            self.state.volume_mouse_mode = "lasso"
        token = self.app.volume.begin_lasso(192, 192)
        await self.app.volume.apply_lasso(token, [[0, 0], [.5, 0], [.5, 1], [0, 1]])
        mask = self.app.volume_renderer.clipping.mask.copy()
        self.app.workspace.select_workspace("2d")
        self.app.volume.zoom_in()
        self.app.workspace.expand_plane("sagittal")
        fields = ("window_width", "window_level", "window_level_preset", "projection_mode",
                  "slab_thickness_mm", "volume_preset", "volume_opacity", "clip_operation",
                  "clip_undo_count", "clip_removed_voxels", "slice_mouse_mode", "volume_mouse_mode")
        settings = {key: self.state[key] for key in fields}
        point = self.app.mpr.position_lps
        viewers = [*self.app.mpr.viewers.values(), self.app.volume_renderer]
        cameras = [(v.scene.renderer.GetActiveCamera(), v.scene.renderer.GetActiveCamera().GetPosition(),
                    v.scene.renderer.GetActiveCamera().GetParallelScale()) for v in viewers]
        image = self.app.dataset.vtk_image
        for _ in range(3):
            self.app.workspace.select_workspace("3d")
            self.app.workspace.select_workspace("2d")
            self.assertEqual(self.state.mpr_layout, "sagittal")
            self.app.workspace.show_overview()
            self.app.workspace.expand_plane("sagittal")
        self.assertEqual({key: self.state[key] for key in fields}, settings)
        np.testing.assert_array_equal(self.app.mpr.position_lps, point)
        self.assertIs(self.app.dataset.vtk_image, image)
        np.testing.assert_array_equal(self.app.volume_renderer.clipping.mask, mask)
        for viewer, (camera, position, scale) in zip(viewers, cameras):
            self.assertIs(viewer.scene.renderer.GetActiveCamera(), camera)
            self.assertEqual(camera.GetPosition(), position)
            self.assertEqual(camera.GetParallelScale(), scale)

    async def test_context_panels_remember_each_workspace_and_do_not_request_frames(self):
        await self.app.dataset.open_patient("patient-a")
        self.reset_frames()
        self.app.workspace.toggle_panel("window")
        self.assertEqual(self.state.panel_2d, "window")
        self.assert_rendered()
        self.app.workspace.select_workspace("3d")
        self.app.workspace.toggle_panel("clipping")
        self.assertEqual(self.state.panel_3d, "clipping")
        self.app.workspace.select_workspace("2d")
        self.assertEqual(self.state.panel_2d, "window")
        self.app.workspace.toggle_panel("window")
        self.assertEqual(self.state.panel_2d, "")
        self.app.workspace.select_workspace("3d")
        self.assertEqual(self.state.panel_3d, "clipping")

    async def test_repeated_selection_invalid_navigation_busy_and_close_do_not_render(self):
        await self.app.dataset.open_patient("patient-a")
        self.reset_frames()
        self.app.workspace.select_workspace("2d")
        self.app.workspace.show_overview()
        self.app.workspace.select_workspace("unknown")
        self.app.workspace.expand_plane("unknown")
        self.app.workspace.toggle_panel("unknown")
        self.assert_rendered()

        self.assertEqual(self.state.active_workspace, "2d")
        self.assertEqual(self.state.mpr_layout, "overview")
        with self.state:
            self.state.dataset_busy = True
        self.app.workspace.select_workspace("3d")
        self.app.workspace.expand_plane("axial")
        self.assertEqual(self.state.active_workspace, "2d")
        self.assertEqual(self.state.mpr_layout, "overview")
        self.assertEqual(self.state.visible_views, [])
        self.app.update_views()
        self.assert_rendered()
        with self.state:
            self.state.dataset_busy = False
        self.reset_frames()
        self.app.close()
        self.app.update_views()
        self.app.workspace.select_workspace("3d")
        self.assert_rendered()

    async def test_lasso_locks_workspace_and_patient_navigation_without_hiding_the_volume(self):
        await self.app.dataset.open_patient('patient-a')
        self.app.workspace.select_workspace('3d')
        with self.state:
            self.state.volume_mouse_mode = 'lasso'
        token = self.app.volume.begin_lasso(192, 192)
        self.app.workspace.select_workspace('2d')
        self.app.dataset.show_patient_browser()
        self.assertEqual(self.state.active_workspace, '3d')
        self.assertFalse(self.state.patient_browser_visible)
        self.assertEqual(self.state.visible_views, ['volume'])
        self.app.volume.cancel_lasso(token)
        self.app.workspace.select_workspace('2d')
        self.assertEqual(self.state.active_workspace, '2d')
