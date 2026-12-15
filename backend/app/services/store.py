import json
import logging
import os
from pathlib import Path
from uuid import UUID

from app.models.schemas import ExperimentRecord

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

    def save(self, record: ExperimentRecord) -> ExperimentRecord:
        record_id_str = str(record.experiment_id)
        self._memory_cache[record_id_str] = record

        filepath = self._file_path(record.experiment_id)
        temp_filepath = filepath.with_suffix(".tmp")

        # Atomic file write
        with open(temp_filepath, "w") as f:
            f.write(record.dump_json(indent=2))
        temp_filepath.replace(filepath)

        return record

    def get(self, experiment_id: UUID) -> ExperimentRecord | None:
        record_id_str = str(experiment_id)
        if record_id_str in self._memory_cache:
            return self._memory_cache[record_id_str]

        filepath = self._file_path(experiment_id)
        if not filepath.exists():
            return None

        with open(filepath) as f:
            data = json.load(f)
            record = ExperimentRecord.load_dict(data)
            self._memory_cache[record_id_str] = record
            return record

    def list_all(self, limit: int = 50) -> list[ExperimentRecord]:
        records: list[ExperimentRecord] = []
        for filepath in self.storage_dir.glob("*.json"):
            try:
                with open(filepath) as f:
                    data = json.load(f)
                    records.append(ExperimentRecord.load_dict(data))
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
