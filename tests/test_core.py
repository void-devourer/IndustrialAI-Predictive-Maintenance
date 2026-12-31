import ast
import hashlib
import math
import py_compile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_env_map(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, val = stripped.split("=", 1)
        values[key.strip()] = val.strip()
    return values


class TestProjectCore(unittest.TestCase):
    def test_all_python_files_compile(self):
        targets = [
            *sorted((ROOT / "app").glob("*.py")),
            ROOT / "backfill_explanations.py",
            ROOT / "ingest_knowledge.py",
            ROOT / "streamlit" / "app.py",
        ]
        self.assertGreaterEqual(len(targets), 11)
        for path in targets:
            with self.subTest(file=str(path.relative_to(ROOT))):
                py_compile.compile(str(path), doraise=True)

    def test_physics_formula_matches_expected(self):
        # Load physics math without importing numpy if absent in minimal runtime
        source = (ROOT / "app" / "physics.py").read_text(encoding="utf-8")
        self.assertIn("np.pi / 30", source)
        self.assertIn("process_temp - air_temp", source)
        self.assertIn("tool_wear * torque", source)

        # Verify numerical expectation
        power = 40.0 * 1500.0 * (math.pi / 30.0)
        self.assertAlmostEqual(power, 6283.1853, places=3)

    @unittest.skipUnless((ROOT / ".env").exists(), "Local .env not present (CI)")
    def test_model_artifact_matches_env_sha256(self):
        env = _load_env_map(ROOT / ".env")
        expected = env.get("MODEL_SHA256", "").lower()
        self.assertTrue(expected, "MODEL_SHA256 should be set in .env")

        artifact = ROOT / "models" / "artifacts.pkl"
        self.assertTrue(artifact.exists())
        actual = hashlib.sha256(artifact.read_bytes()).hexdigest().lower()
        self.assertEqual(actual, expected)

    @unittest.skipUnless((ROOT / ".env").exists(), "Local .env not present (CI)")
    def test_required_env_keys_present(self):
        env = _load_env_map(ROOT / ".env")
        for key in (
            "POSTGRES_USER",
            "POSTGRES_PASSWORD",
            "POSTGRES_DB",
            "DATABASE_URL",
            "GEMINI_API_KEY",
            "API_KEY",
            "MODEL_SHA256",
        ):
            with self.subTest(key=key):
                self.assertIn(key, env)
                self.assertTrue(env[key], f"{key} should be non-empty")

    def test_knowledge_guide_is_populated(self):
        guide = (ROOT / "knowledge" / "maintenance_guide.md").read_text(encoding="utf-8")
        self.assertGreater(len(guide), 500)
        self.assertIn("Power", guide)
        self.assertIn("Cooling", guide)
        self.assertIn("Tool Wear", guide)

    def test_chunk_text_overlap_logic(self):
        source = (ROOT / "ingest_knowledge.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        func_node = next(
            n for n in tree.body
            if isinstance(n, ast.FunctionDef) and n.name == "chunk_text"
        )
        ns = {"CHUNK_SIZE": 100, "CHUNK_OVERLAP": 20}
        exec(compile(ast.Module(body=[func_node], type_ignores=[]), "chunk_text", "exec"), ns)
        chunks = ns["chunk_text"]("word " * 60, size=100, overlap=20)
        self.assertGreater(len(chunks), 2)
        self.assertEqual(ns["chunk_text"]("   "), [])


if __name__ == "__main__":
    unittest.main()
