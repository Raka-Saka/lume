from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path


@dataclass
class Config:
    last_catalog: str | None = None
    recent_catalogs: list[str] = field(default_factory=list)
    sort_mode: str = "date"  # date | orientation | rating | filename
    last_selection_hash: str | None = None

    def to_json(self) -> str:
        return json.dumps(asdict(self), indent=2)

    @classmethod
    def from_dict(cls, data: dict) -> "Config":
        c = cls()
        names = {f.name for f in fields(cls)}
        for k, v in data.items():
            if k in names:
                setattr(c, k, v)
        return c


def config_path() -> Path:
    p = Path.home() / ".nikonb"
    p.mkdir(parents=True, exist_ok=True)
    return p / "config.json"


def load() -> Config:
    p = config_path()
    if not p.exists():
        return Config()
    try:
        return Config.from_dict(json.loads(p.read_text(encoding="utf-8")))
    except Exception:
        return Config()


def save(cfg: Config) -> None:
    config_path().write_text(cfg.to_json(), encoding="utf-8")


def remember_catalog(cfg: Config, root: Path) -> Config:
    root_str = str(root.resolve())
    cfg.last_catalog = root_str
    cfg.recent_catalogs = [root_str] + [
        r for r in cfg.recent_catalogs if r != root_str
    ]
    cfg.recent_catalogs = cfg.recent_catalogs[:10]
    save(cfg)
    return cfg
