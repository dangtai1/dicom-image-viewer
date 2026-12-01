"""Application settings and command-line parsing."""

import argparse
from dataclasses import dataclass, field
from pathlib import Path
from typing import Sequence


@dataclass(frozen=True)
class AppConfig:
    host: str = "127.0.0.1"
    port: int = 8080
    data_dir: Path = field(default_factory=lambda: Path("data").resolve())
    open_browser: bool = True
    title: str = "Medical Viewer"

    def __post_init__(self) -> None:
        if not self.host.strip():
            raise ValueError("host must not be blank")
        if not 1 <= self.port <= 65535:
            raise ValueError("port must be between 1 and 65535")


def parse_config(argv: Sequence[str] | None = None) -> AppConfig:
    """Parse startup options without creating a server or loading a dataset."""
    defaults = AppConfig()
    parser = argparse.ArgumentParser(
        description="Start the Trame DICOM medical viewer.",
        allow_abbrev=False,
    )
    parser.add_argument("--host", default=defaults.host, help="Bind address (default: %(default)s)")
    parser.add_argument("--port", type=int, default=defaults.port, help="HTTP port (default: %(default)s)")
    parser.add_argument(
        "--data-dir", type=Path, default=defaults.data_dir,
        help="Root containing patient folders (default: ./data); open a patient from the UI",
    )
    parser.add_argument(
        "--server", action="store_true",
        help="Start without automatically opening a browser",
    )
    args = parser.parse_args(argv)
    try:
        return AppConfig(
            host=args.host,
            port=args.port,
            data_dir=args.data_dir.expanduser().resolve(),
            open_browser=not args.server,
        )
    except ValueError as error:
        parser.error(str(error))
