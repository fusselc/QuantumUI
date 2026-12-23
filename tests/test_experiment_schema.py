import json
import sys
import tempfile
import unittest
from pathlib import Path
from uuid import UUID

backend_dir = Path(__file__).resolve().parent.parent / "backend"
sys.path.insert(0, str(backend_dir))

from app.models.json_schema import SCHEMA_ARTIFACT_PATH, canonical_schema_json, experiment_record_json_schema
from app.models.schemas import ExperimentRecord
from app.services.schema_migrate import (
    ExperimentRecordLoadError,
    UnsupportedExperimentSchemaError,
    load_experiment_payload,
    migrate_experiment_dict,
)
from app.services.store import ExperimentStore
from jsonschema import Draft202012Validator

FIXTURE_DIR = Path(__file__).resolve().parent / "fixtures" / "experiment_records"
LEGACY_EXPERIMENT_ID = UUID("11111111-1111-4111-8111-111111111111")


def _load_fixture(name: str) -> dict:
    return json.loads((FIXTURE_DIR / name).read_text(encoding="utf-8"))


class TestExperimentSchemaMigration(unittest.TestCase):
    def test_unversioned_v010_migrates_without_content_loss(self):
        raw = _load_fixture("unversioned_v010.json")
        record, changed = load_experiment_payload(raw)
        self.assertTrue(changed)
        self.assertEqual(record.schema_version, "1.1.0")
        self.assertEqual(record.provenance.schema_version, "1.1.0")
        self.assertEqual(record.prompt_text, raw["prompt_text"])
        self.assertEqual(record.generated_code, raw["generated_code"])
        self.assertEqual(record.execution_history[0].raw_result, raw["execution_history"][0]["raw_result"])
        self.assertEqual(record.execution_history[0].shots, 1024)
        self.assertEqual(record.execution_history[0].completed_at, raw["execution_history"][0]["completed_at"])
        self.assertTrue(record.sharing_state.private)
        self.assertFalse(record.sharing_state.dataset)
        self.assertFalse(record.provenance.hardware_confirmed)
        self.assertEqual(record.execution_history[0].prompt_text, record.prompt_text)
        self.assertEqual(record.execution_history[0].backend_id, "aer_simulator")
        self.assertTrue(record.execution_history[0].consent_private)
        self.assertFalse(record.execution_history[0].hardware_confirmed)
        self.assertEqual(len(record.code_version_history), 1)
        self.assertEqual(record.code_version_history[0].author, "ai")
        self.assertEqual(record.code_version_history[0].code, record.generated_code)

    def test_nested_and_explicit_legacy_versions_migrate(self):
        for name in ("nested_schema_1_0_0.json", "explicit_0_1_0.json", "explicit_1_0_0.json"):
            with self.subTest(name=name):
                record, changed = load_experiment_payload(_load_fixture(name))
                self.assertTrue(changed)
                self.assertEqual(record.schema_version, "1.1.0")
                self.assertEqual(record.prompt_text, "Show superposition happen")
                self.assertTrue(record.sharing_state.private)

    def test_migration_is_idempotent(self):
        raw = _load_fixture("unversioned_v010.json")
        first = migrate_experiment_dict(raw)
        second = migrate_experiment_dict(first)
        self.assertEqual(first, second)
        record, changed = load_experiment_payload(first)
        self.assertFalse(changed)
        self.assertEqual(record.schema_version, "1.1.0")

    def test_current_schema_is_identity(self):
        raw = _load_fixture("current_1_1_0.json")
        record, changed = load_experiment_payload(raw)
        self.assertFalse(changed)
        self.assertEqual(json.loads(record.dump_json()), raw)

    def test_missing_sharing_and_hardware_flags_default_private(self):
        raw = _load_fixture("unversioned_v010.json")
        raw["sharing_state"] = {"private": False}
        raw["provenance"].pop("hardware_confirmed", None)
        record, _changed = load_experiment_payload(raw)
        self.assertTrue(record.sharing_state.private)
        self.assertFalse(record.sharing_state.repository)
        self.assertFalse(record.sharing_state.dataset)
        self.assertFalse(record.sharing_state.social)
        self.assertFalse(record.sharing_state.research_package)
        self.assertFalse(record.provenance.hardware_confirmed)

    def test_future_schema_fails_closed(self):
        with self.assertRaises(UnsupportedExperimentSchemaError):
            load_experiment_payload(_load_fixture("future_2_0_0.json"))

    def test_unknown_schema_version_fails_closed(self):
        raw = _load_fixture("current_1_1_0.json")
        raw["schema_version"] = "1.2.0"
        with self.assertRaises(UnsupportedExperimentSchemaError):
            load_experiment_payload(raw)

    def test_corrupt_payload_fails_closed(self):
        with self.assertRaises(ExperimentRecordLoadError):
            load_experiment_payload(["not", "an", "object"])
        with self.assertRaises(ExperimentRecordLoadError):
            load_experiment_payload({"prompt_text": "missing generated code"})

    def test_current_schema_rejects_extra_fields(self):
        with self.assertRaises(ExperimentRecordLoadError):
            load_experiment_payload(_load_fixture("current_with_extra_field.json"))

    def test_derived_privacy_cannot_diverge_from_channel_flags(self):
        record = ExperimentRecord(prompt_text="Private by default", generated_code="qc = QuantumCircuit(1)")
        self.assertTrue(record.sharing_state.private)
        record.sharing_state.dataset = True
        record.sharing_state.private = True
        normalized = ExperimentRecord.load_dict(json.loads(record.dump_json()))
        self.assertFalse(normalized.sharing_state.private)
        self.assertTrue(normalized.sharing_state.dataset)


class TestExperimentStoreMigration(unittest.TestCase):
    def test_store_rewrites_legacy_file_on_load(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            store = ExperimentStore(storage_dir=Path(tmpdir))
            fixture = FIXTURE_DIR / "unversioned_v010.json"
            target = Path(tmpdir) / f"{LEGACY_EXPERIMENT_ID}.json"
            target.write_text(fixture.read_text(encoding="utf-8"), encoding="utf-8")

            loaded = store.get(LEGACY_EXPERIMENT_ID)
            self.assertIsNotNone(loaded)
            assert loaded is not None
            self.assertEqual(loaded.schema_version, "1.1.0")
            rewritten = json.loads(target.read_text(encoding="utf-8"))
            self.assertEqual(rewritten["schema_version"], "1.1.0")
            self.assertEqual(rewritten["prompt_text"], loaded.prompt_text)
            self.assertEqual(rewritten["generated_code"], loaded.generated_code)

            first_bytes = target.read_bytes()
            store._memory_cache.clear()
            reloaded = store.get(LEGACY_EXPERIMENT_ID)
            self.assertIsNotNone(reloaded)
            self.assertEqual(target.read_bytes(), first_bytes)

    def test_store_get_corrupt_and_future_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            store = ExperimentStore(storage_dir=Path(tmpdir))
            corrupt_id = UUID("22222222-2222-4222-8222-222222222222")
            future_id = UUID("33333333-3333-4333-8333-333333333333")
            (Path(tmpdir) / f"{corrupt_id}.json").write_text("{ not json", encoding="utf-8")
            future = _load_fixture("future_2_0_0.json")
            future["experiment_id"] = str(future_id)
            future_path = Path(tmpdir) / f"{future_id}.json"
            future_path.write_text(json.dumps(future, indent=2), encoding="utf-8")

            with self.assertRaises(ExperimentRecordLoadError):
                store.get(corrupt_id)
            with self.assertRaises(UnsupportedExperimentSchemaError):
                store.get(future_id)
            self.assertEqual(json.loads(future_path.read_text(encoding="utf-8"))["schema_version"], "2.0.0")

    def test_list_skips_unreadable_files(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            store = ExperimentStore(storage_dir=Path(tmpdir))
            rec = ExperimentRecord(prompt_text="Keep me", generated_code="qc = QuantumCircuit(1)")
            store.save(rec)
            (Path(tmpdir) / "corrupt.json").write_text("{ bad", encoding="utf-8")
            listed = store.list_all()
            self.assertEqual(len(listed), 1)
            self.assertEqual(listed[0].prompt_text, "Keep me")


class TestExperimentJsonSchema(unittest.TestCase):
    def test_committed_schema_matches_pydantic_models(self):
        committed = SCHEMA_ARTIFACT_PATH.read_text(encoding="utf-8")
        self.assertEqual(committed, canonical_schema_json())
        generated = experiment_record_json_schema()
        self.assertEqual(generated["properties"]["schema_version"]["const"], "1.1.0")
        self.assertFalse(generated["additionalProperties"])

    def test_saved_record_validates_against_committed_schema(self):
        schema = json.loads(SCHEMA_ARTIFACT_PATH.read_text(encoding="utf-8"))
        validator = Draft202012Validator(schema)
        record = ExperimentRecord(prompt_text="Schema instance", generated_code="qc = QuantumCircuit(1)")
        validator.validate(json.loads(record.dump_json()))
        migrated = migrate_experiment_dict(_load_fixture("unversioned_v010.json"))
        validator.validate(migrated)


if __name__ == "__main__":
    unittest.main()
