from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Iterable


def slugify(value: str) -> str:
    value = value.lower().strip()
    value = re.sub(r"[^a-z0-9]+", "-", value)
    return value.strip("-") or "item"


def normalize_space(value: str) -> str:
    return re.sub(r"\s+", " ", value or "").strip()


def normalize_thermal_text(value: str) -> str:
    compact = normalize_space(value)
    compact = compact.replace(" C", " C")
    compact = re.sub(r"(?<=\d)\s+\.\s+(?=\d)", ".", compact)
    compact = re.sub(r"(?<=\d)\s+(?=\d)", "", compact)
    compact = compact.replace("H o t s p o t", "Hot spot")
    compact = compact.replace("C o l d s p o t", "Cold spot")
    compact = compact.replace("E m i s s i v i t y", "Emissivity")
    compact = compact.replace("R e f l e c t e d t e m p e r a t u r e", "Reflected temperature")
    compact = compact.replace("T h e r m a l i m a g e", "Thermal image")
    compact = compact.replace("D e v i c e", "Device")
    compact = compact.replace("S e r i a l N u m b e r", "Serial Number")
    return compact


def sha1_bytes(data: bytes) -> str:
    return hashlib.sha1(data).hexdigest()


def ensure_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def write_json(path: Path, payload: object) -> None:
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")


def take_excerpt(lines: Iterable[str], limit: int = 240) -> str:
    joined = normalize_space(" ".join(line for line in lines if line))
    return joined[:limit]

