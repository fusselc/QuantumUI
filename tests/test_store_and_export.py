import sys
import tempfile
import unittest
import warnings
from pathlib import Path
from uuid import uuid4

import nbformat

backend_dir = Path(__file__).resolve().parent.parent / "backend"
sys.path.insert(0, str(backend_dir))

from app.models.schemas import ExperimentRecord
from app.services.export import ExportService
from app.services.store import ExperimentStore


class TestStoreAndExport(unittest.TestCase):
    def test_store_crud(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            store = ExperimentStore(storage_dir=Path(tmpdir))
            rec = ExperimentRecord(
                experiment_id=uuid4(), prompt_text="Test prompt", generated_code="qc = QuantumCircuit(1)"
            )
            saved = store.save(rec)
            self.assertEqual(saved.experiment_id, rec.experiment_id)

            fetched = store.get(rec.experiment_id)
            self.assertIsNotNone(fetched)
            self.assertEqual(fetched.prompt_text, "Test prompt")
            self.assertEqual(fetched.schema_version, "1.1.0")
            self.assertTrue(fetched.sharing_state.private)
            self.assertFalse(fetched.provenance.hardware_confirmed)

            all_recs = store.list_all()
            self.assertEqual(len(all_recs), 1)

            deleted = store.delete(rec.experiment_id)
            self.assertTrue(deleted)
            self.assertIsNone(store.get(rec.experiment_id))

    def test_default_storage_is_checkout_data(self):
        import os

        from app.services.store import default_storage_dir

        previous = os.environ.pop("QUANTUMUI_DATA_DIR", None)
        try:
            path = default_storage_dir()
        finally:
            if previous is not None:
                os.environ["QUANTUMUI_DATA_DIR"] = previous
        self.assertEqual(path.name, "experiments")
        self.assertEqual(path.parent.name, "data")
        self.assertNotIn("tmp", path.parts)

    def test_exported_notebook_is_valid_without_warnings(self):
        record = ExperimentRecord(prompt_text="Bell", generated_code="qc = None")
        notebook = ExportService.to_jupyter_notebook(record)
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            nbformat.validate(nbformat.from_dict(notebook))
        self.assertEqual([cell["id"] for cell in notebook["cells"]], [f"cell-{n}" for n in range(1, 6)])

    def test_export_jupyter_notebook(self):
        rec = ExperimentRecord(
            experiment_id=uuid4(),
            prompt_text="Superposition test",
            generated_code="from qiskit import QuantumCircuit\nqc = QuantumCircuit(1)\nqc.h(0)\nqc.measure_all()",
        )
        nb = ExportService.to_jupyter_notebook(rec)
        self.assertIn("cells", nb)
        notebook_text = "\n".join("".join(cell.get("source", [])) for cell in nb["cells"])
        self.assertIn("Superposition test", notebook_text)
        self.assertIn("qc.h(0)", notebook_text)
        self.assertIn("Schema: `1.1.0`", notebook_text)
        lowered = notebook_text.lower()
        self.assertNotIn("api_key", lowered)
        self.assertNotIn("ibmq_api_token", lowered)
        self.assertNotIn("openai", lowered)


if __name__ == "__main__":
    unittest.main()
