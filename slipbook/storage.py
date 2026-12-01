from __future__ import annotations

import json
import os
import threading
import uuid
from datetime import datetime
from pathlib import Path


def _corrupt_backup_path(path: Path) -> Path:
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    suffix = f"{path.suffix}.corrupt.{timestamp}"
    candidate = path.with_suffix(suffix)
    index = 2
    while candidate.exists():
        candidate = path.with_suffix(f"{suffix}.{index}")
        index += 1
    return candidate


def backup_corrupt_json(path: Path, raw_text: str) -> Path:
    backup_path = _corrupt_backup_path(path)
    backup_path.parent.mkdir(parents=True, exist_ok=True)
    backup_path.write_text(raw_text, encoding="utf-8")
    return backup_path


def read_json(path: Path) -> object | None:
    try:
        raw_text = path.read_text(encoding="utf-8")
    except OSError:
        return None

    sanitized = raw_text.lstrip("\ufeff")
    if not sanitized.strip("\0\r\n\t "):
        backup_corrupt_json(path, raw_text)
        return None

    try:
        return json.loads(sanitized)
    except json.JSONDecodeError:
        backup_corrupt_json(path, raw_text)
        return None


def atomic_write_json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_name(
        f"{path.name}.{os.getpid()}.{threading.get_ident()}.{uuid.uuid4().hex}.tmp"
    )
    try:
        temporary_path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        temporary_path.replace(path)
    finally:
        try:
            temporary_path.unlink()
        except FileNotFoundError:
            pass
