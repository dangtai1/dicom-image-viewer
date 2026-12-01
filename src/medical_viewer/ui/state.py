"""Initial browser-visible state; large data and VTK objects stay in Python."""

from trame_server.state import State

from medical_viewer.config import AppConfig
from medical_viewer.presets.window_level import DEFAULT_WINDOW_LEVEL
from medical_viewer.presets.volume import DEFAULT_VOLUME_PRESET
from medical_viewer.visualization.mip_viewer import DEFAULT_SLAB_MM


def initialize_state(state: State, config: AppConfig) -> None:
    state.update({
        "trame__title": config.title,
        "app_title": config.title,
        "startup_message": "Trame Server đang hoạt động.",
        "dataset_directory": str(config.data_dir),
        "patient_ids": [],
        "patient_list_error": "",
        "patient_browser_visible": True,
        "selected_patient_id": "",
        "loaded_patient_id": "",
        "active_workspace": "2d",
        "mpr_layout": "overview",
        "active_plane": "axial",
        "panel_2d": "",
        "panel_3d": "",
        "visible_views": [],
        "dataset_busy": False,
        "dataset_error": "",
        "scan_warning": "",
        "scan_info": None,
        "series_options": [],
        "selected_series_uid": None,
        "volume_info": None,
        "slice_ready": False,
        "slice_min": 0,
        "slice_max": 0,
        "slice_index": 0,
        "slice_zoom_percent": 100,
        "window_width": DEFAULT_WINDOW_LEVEL[0],
        "window_level": DEFAULT_WINDOW_LEVEL[1],
        "window_level_preset": "Soft Tissue",
        "slice_mouse_mode": "pan",
        "mpr_position_lps": [0., 0., 0.],
        "projection_mode": "slice",
        "slab_thickness_mm": DEFAULT_SLAB_MM,
        "slab_max_mm": DEFAULT_SLAB_MM,
        "clip_operation": "remove_inside",
        "clip_busy": False,
        "clip_drawing": False,
        "clip_error": "",
        "clip_notice": "",
        "clip_undo_count": 0,
        "clip_redo_count": 0,
        "clip_removed_voxels": 0,
        "clip_history_limited": False,
        "clip_last_ms": 0.,
        "volume_ready": False,
        "volume_preset": DEFAULT_VOLUME_PRESET,
        "volume_render_mode": "composite",
        "volume_mouse_mode": "rotate",
        "volume_opacity": 1.0,
        "volume_red": 1.0,
        "volume_green": 1.0,
        "volume_blue": 1.0,
        "volume_shading": True,
        "volume_zoom_percent": 100.,
    })
    for plane in ("axial", "coronal", "sagittal"):
        state.update({
            f"{plane}_position": 0., f"{plane}_min": 0., f"{plane}_max": 0.,
            f"{plane}_step": 1., f"{plane}_zoom_percent": 100.,
        })
