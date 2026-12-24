from __future__ import annotations

import json
from dataclasses import dataclass, field, asdict, fields
from typing import List
from datetime import datetime

@dataclass
class Prefix:
    name: str
    path: str
    runner: str
    type: str
    codecs: str = ""
    winetricks: str = ""
    fonts: bool = False
    update_date: str = datetime.today().strftime('%Y-%m-%d %H:%M:%S')
    wayland: bool = False
    dpi: bool = False
    threetwop: bool = False
    dxvk: str = ""
    envvar: dict[str, str] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, name: str, data: dict):
        temp_data = dict(data)
        temp_data.pop("name", None)
        known = {f.name for f in fields(cls)} - {"name"}
        filtered = {k: v for k, v in temp_data.items() if k in known}
        raw_env = filtered.get("envvar")
        if isinstance(raw_env, dict):
            filtered["envvar"] = {
                str(k): str(v) for k, v in raw_env.items() if str(k).strip()
            }
        else:
            filtered["envvar"] = {}
        return cls(name=name, **filtered)

    def to_dict(self) -> dict:
        data = asdict(self)
        return data