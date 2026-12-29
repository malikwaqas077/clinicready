from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="CLINICREADY_")
    base_path: str = ""
    assets: Path = ROOT / "backend" / "clinicready" / "assets"
    web: Path = ROOT / "frontend"
    agents: Path = ROOT / "agents"
    data: Path = ROOT / "data"
    max_workspaces: int = 400
    max_upload_kb: int = 512


settings = Settings()
