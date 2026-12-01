"""Inspect a directory or reconstruct a selected CT series without a browser."""

import argparse
import json
from pathlib import Path

from medical_viewer.core.dicom_loader import load_series, scan_series, select_series
from medical_viewer.core.errors import DicomError


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", nargs="?", type=Path, default=Path("data"))
    parser.add_argument("--load", action="store_true", help="Reconstruct a HU volume")
    parser.add_argument("--series-uid", help="Select and load this SeriesInstanceUID")
    args = parser.parse_args(argv)
    try:
        result = scan_series(args.directory)
        summary = {
            "series": [
                {"uid": s.uid, "modality": s.modality, "description": s.description, "instances": s.instance_count}
                for s in result.series
            ],
            "non_dicom_files": len(result.skipped_files),
            "issues": [{"path": str(issue.path), "message": issue.message} for issue in result.issues],
        }
        if args.load or args.series_uid:
            volume = load_series(select_series(result, args.series_uid))
            summary["volume"] = {
                "series_uid": volume.series_uid,
                "shape_zyx": list(volume.data.shape),
                "spacing_zyx_mm": list(volume.geometry.spacing),
                "origin_lps_mm": list(volume.geometry.origin),
                "direction_zyx_to_lps": volume.geometry.direction.tolist(),
                "affine_zyx_to_lps": volume.geometry.affine.tolist(),
                "dtype": str(volume.data.dtype),
                "units": volume.units,
                "hu_range": [float(volume.data.min()), float(volume.data.max())],
            }
    except DicomError as error:
        parser.exit(1, f"Error: {error}\n")
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
