import os
from dataclasses import dataclass
from pathlib import Path


def sqlite_url(path: Path) -> str:
    return "sqlite:///" + path.resolve().as_posix()


@dataclass
class Settings:
    db_url: str
    secret: str
    uploads_dir: str
    integration_key: str
    data_dir: str

    @classmethod
    def from_env(cls) -> "Settings":
        root = Path(__file__).resolve().parent.parent
        data = Path(os.environ.get("NORTHLINE_DATA", root / "data"))
        db_override = os.environ.get("NORTHLINE_DB")
        return cls(
            db_url=db_override or sqlite_url(data / "northline.db"),
            secret=os.environ.get("NORTHLINE_SECRET", "northline-demo-secret"),
            uploads_dir=str(Path(os.environ.get("NORTHLINE_UPLOADS", data / "uploads"))),
            integration_key=os.environ.get("NORTHLINE_INTEGRATION_KEY", "demo-uipath-key"),
            data_dir=str(data),
        )
