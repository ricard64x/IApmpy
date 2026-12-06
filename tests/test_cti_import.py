import importlib.util
from pathlib import Path
import unittest

path = Path(__file__).resolve().parents[1] / "backend/app/services/cti_import.py"
spec = importlib.util.spec_from_file_location("cti_import", path)
cti = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cti)


class ImportTests(unittest.TestCase):
    def test_summary_deduplicates_without_returning_payload(self):
        item = {"type": "indicator", "id": "indicator--12345678-1234-1234-1234-123456789abc", "pattern": "untrusted"}
        result = cti.summarize_bundle({"type": "bundle", "objects": [item, item]})
        self.assertEqual(result["types"], {"indicator": 1})
        self.assertEqual(result["object_count"], 2)
        self.assertNotIn("untrusted", str(result))
        self.assertFalse(result["verified"])

    def test_invalid_inputs(self):
        for value in (None, {}, {"type": "bundle", "objects": [None]},
                      {"type": "bundle", "objects": [{}] * 1001}):
            with self.assertRaises(ValueError):
                cti.summarize_bundle(value)


if __name__ == "__main__":
    unittest.main()
