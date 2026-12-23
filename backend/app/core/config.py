from __future__ import annotations
from functools import lru_cache
from pathlib import Path
from pydantic import Field, ValidationInfo, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

UPDATE_CHECK_URL_DEFAULT = (
    "https://api.github.com/repos/lydarr-app/lydarr/releases/latest"
)
REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        populate_by_name=True,
    )
    config_dir: Path = Path("/config")
    version_build: str = Field(default="", alias="LYDARR_VERSION_BUILD")
    git_sha: str = Field(default="", alias="LYDARR_GIT_SHA")
    version_tag: str = Field(default="", alias="LYDARR_VERSION_TAG")
    db_path: Path | None = None
    backups_dir: Path | None = None
    frontend_dir: Path = Path("frontend/dist")
    listen_file: Path | None = None
    ffmpeg_path: str = "ffmpeg"
    ffprobe_path: str = "ffprobe"
    update_check_url: str = UPDATE_CHECK_URL_DEFAULT
    tz: str = "UTC"
    scheduler_tasks: str = ""
    show_hidden: bool = False

    @property
    def scheduled_task_names(self) -> frozenset[str]:
        return frozenset(
            (
                trozo.strip().lower()
                for trozo in self.scheduler_tasks.split(",")
                if trozo.strip()
            )
        )

    db_busy_timeout_ms: int = Field(default=5000, ge=0)
    db_echo: bool = False

    @field_validator("ffmpeg_path", "ffprobe_path")
    @classmethod
    def _binario(cls, value: str, info: ValidationInfo) -> str:
        return value.strip() or info.field_name.removesuffix("_path")

    @field_validator("update_check_url")
    @classmethod
    def _servicio_de_versiones(cls, value: str) -> str:
        limpia = value.strip()
        if not limpia.lower().startswith(("http://", "https://")):
            return UPDATE_CHECK_URL_DEFAULT
        return limpia

    @field_validator(
        "config_dir", "db_path", "backups_dir", "frontend_dir", "listen_file"
    )
    @classmethod
    def _resolve_path(cls, value: Path | None) -> Path | None:
        if value is None or value.is_absolute():
            return value
        return (REPO_ROOT / value).resolve()

    @property
    def database_path(self) -> Path:
        return self.db_path or self.config_dir / "lydarr.db"

    @property
    def logs_dir(self) -> Path:
        return self.config_dir / "logs"

    @property
    def mediacover_dir(self) -> Path:
        return self.config_dir / "mediacover"

    @property
    def transcoded_dir(self) -> Path:
        return self.config_dir / "transcoded"

    @property
    def backups_path(self) -> Path:
        return self.backups_dir or self.config_dir / "backups"

    @property
    def database_url(self) -> str:
        return f"sqlite+aiosqlite:///{self.database_path}"

    @property
    def sync_database_url(self) -> str:
        return f"sqlite:///{self.database_path}"

    def ensure_db_directory(self) -> None:
        self.database_path.parent.mkdir(parents=True, exist_ok=True)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
