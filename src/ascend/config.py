from __future__ import annotations

import os
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


def _data_home() -> Path:
    base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return base / "ascend"


_REPO_ROOT = Path(__file__).resolve().parents[2]


def _config_home() -> Path:
    base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / "ascend"


class Settings(BaseSettings):
    """Runtime configuration.

    Defaults are stable per-user paths, not repository-relative paths, so the same
    database/vault is used regardless of the working directory. Every value can be
    overridden with an ASCEND_* environment variable or .env entry.
    """

    # .env is read from the repository and the config dir, not the working directory,
    # so the globally installed `ascend` command behaves the same from any folder.
    model_config = SettingsConfigDict(
        env_prefix="ASCEND_",
        env_file=(_REPO_ROOT / ".env", _config_home() / ".env"),
        extra="ignore",
    )

    home: Path = Field(default_factory=_data_home)
    config_home: Path = Field(default_factory=_config_home)
    vault_path: Path | None = None
    api_host: str = "127.0.0.1"
    api_port: int = 8742
    log_level: str = "INFO"

    google_client_id: str | None = None
    google_client_secret: str | None = None
    google_redirect_uri: str = "http://127.0.0.1:8742/api/v1/sync/google/callback"
    google_drive_folder: str = "Ascend"

    llama_base_url: str = "http://127.0.0.1:8080"
    llama_model: str | None = None
    syncthing_url: str = "http://127.0.0.1:8384"

    open_meteo_url: str = "https://api.open-meteo.com/v1/forecast"
    air_quality_url: str = "https://air-quality-api.open-meteo.com/v1/air-quality"
    holidays_url: str = "https://date.nager.at/api/v3/PublicHolidays"
    fx_url: str = "https://api.frankfurter.app/latest"
    reverse_geocode_url: str = "https://nominatim.openstreetmap.org/reverse"
    ip_geolocation_url: str = "https://ipwho.is/"
    fx_base: str = "BRL"
    fx_symbols: str = "USD,EUR"

    # Terminal tools (see infrastructure/extended_tools.py and public_tools.py)
    dsn_url: str = "https://eyes.nasa.gov/dsn/data/dsn.xml"
    dsn_config_url: str = "https://eyes.nasa.gov/dsn/config.xml"
    nasa_apod_url: str = "https://api.nasa.gov/planetary/apod"
    nasa_api_key: str = "DEMO_KEY"
    periodic_table_url: str = "https://pubchem.ncbi.nlm.nih.gov/rest/pug/periodictable/JSON"
    wttr_url: str = "https://wttr.in"
    hget_max_bytes: int = 2_000_000
    tool_timeout_seconds: float = 15.0
    birdnet_command: str = "birdnet-analyze"
    birdnet_timeout_seconds: float = 600.0
    bibliography_path: Path | None = None
    skyfield_ephemeris: str = "de421.bsp"

    aws_profile: str | None = None
    aws_credit_total: float = 100.0

    @property
    def database_path(self) -> Path:
        return self.home / "ascend.db"

    @property
    def resolved_vault_path(self) -> Path:
        return (self.vault_path or (self.home / "vault")).expanduser().resolve()

    @property
    def google_token_path(self) -> Path:
        return self.config_home / "google_tokens.json"

    @property
    def google_credentials_path(self) -> Path:
        return self.config_home / "google_credentials.json"

    @property
    def downloads_path(self) -> Path:
        return self.home / "downloads"

    @property
    def aws_snapshot_path(self) -> Path:
        return self.home / "aws"

    def ensure_directories(self) -> None:
        self.home = self.home.expanduser().resolve()
        self.config_home = self.config_home.expanduser().resolve()
        self.vault_path = self.resolved_vault_path
        self.home.mkdir(parents=True, exist_ok=True)
        self.config_home.mkdir(parents=True, exist_ok=True)
        self.vault_path.mkdir(parents=True, exist_ok=True)
        self.downloads_path.mkdir(parents=True, exist_ok=True)
