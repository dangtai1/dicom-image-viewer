"""Run with ``python -m medical_viewer`` or the ``medical-viewer`` command."""

from typing import Sequence

from medical_viewer.config import parse_config

from medical_viewer.app import MedicalViewerApp

def main(argv: Sequence[str] | None = None) -> None:
    config = parse_config(argv)
    
    MedicalViewerApp(config).start()


if __name__ == "__main__":
    main()
