import json
import logging
import os
from pathlib import Path
from uuid import UUID

from app.models.schemas import ExperimentRecord
from app.services.schema_migrate import (
    ExperimentRecordLoadError,
    load_experiment_payload,
)

logger = logging.getLogger(__name__)


def default_storage_dir() -> Path:
    """Private experiment files live under the checkout, not a temp directory."""
    configured = os.getenv("QUANTUMUI_DATA_DIR")
    if configured:
        return Path(configured)

    here = Path(__file__).resolve()
    backend_root = here.parents[2]
    repo_root = here.parents[3]
    if (repo_root / "frontend").exists():
        return repo_root / "data" / "experiments"
    return backend_root / "data" / "experiments"


class ExperimentStore:
    def __init__(self, storage_dir: Path | None = None):
        if storage_dir is None:
            self.storage_dir = default_storage_dir()
        else:
            self.storage_dir = Path(storage_dir)
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        self._memory_cache: dict[str, ExperimentRecord] = {}

    def _file_path(self, experiment_id: UUID) -> Path:
        return self.storage_dir / f"{experiment_id}.json"

    def _write_record(self, record: ExperimentRecord) -> None:
        filepath = self._file_path(record.experiment_id)
        temp_filepath = filepath.with_suffix(".tmp")

        # Atomic file write
        with open(temp_filepath, "w", encoding="utf-8") as f:
            f.write(record.dump_json(indent=2))
        temp_filepath.replace(filepath)

    def _read_record_file(self, filepath: Path) -> tuple[ExperimentRecord, bool]:
        try:
            with open(filepath, encoding="utf-8") as f:
                data = json.load(f)
        except json.JSONDecodeError as exc:
            raise ExperimentRecordLoadError("This experiment file is not valid JSON.") from exc
        except OSError as exc:
            raise ExperimentRecordLoadError("This experiment file could not be read.") from exc
        return load_experiment_payload(data)

    def save(self, record: ExperimentRecord) -> ExperimentRecord:
        normalized, _changed = load_experiment_payload(json.loads(record.dump_json()))
        record_id_str = str(normalized.experiment_id)
        self._memory_cache[record_id_str] = normalized
        self._write_record(normalized)
        return normalized

    def get(self, experiment_id: UUID) -> ExperimentRecord | None:
        record_id_str = str(experiment_id)
        if record_id_str in self._memory_cache:
            return self._memory_cache[record_id_str]

        filepath = self._file_path(experiment_id)
        if not filepath.exists():
            return None

        record, should_rewrite = self._read_record_file(filepath)
        if should_rewrite:
            self._write_record(record)
        self._memory_cache[record_id_str] = record
        return record

    def list_all(self, limit: int = 50) -> list[ExperimentRecord]:
        records: list[ExperimentRecord] = []
        for filepath in self.storage_dir.glob("*.json"):
            try:
                record, should_rewrite = self._read_record_file(filepath)
                if should_rewrite:
                    self._write_record(record)
                self._memory_cache[str(record.experiment_id)] = record
                records.append(record)
            except Exception:
                logger.warning("Skipping unreadable experiment file %s", filepath.name)
                continue
        records.sort(key=lambda r: r.created_at, reverse=True)
        return records[:limit]

    def delete(self, experiment_id: UUID) -> bool:
        record_id_str = str(experiment_id)
        self._memory_cache.pop(record_id_str, None)
        filepath = self._file_path(experiment_id)
        if filepath.exists():
            filepath.unlink()
            return True
        return False
