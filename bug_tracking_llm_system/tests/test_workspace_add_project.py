"""Workspace "新增專案": add a project folder to integration_config.json from the UI."""

from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
WORKSPACE_ROOT = PROJECT_ROOT.parent


def _has(*modules: str) -> bool:
    return all(importlib.util.find_spec(name) is not None for name in modules)


@unittest.skipUnless(_has("numpy", "sklearn", "requests"), "workspace server needs numpy, scikit-learn, requests")
class AddProjectTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.config_path = self.root / "integration_config.json"
        self.config_path.write_text(json.dumps({
            "workspace_root": str(WORKSPACE_ROOT), "store_dir": str(self.root / "store"),
            "priority": {"model_path": str(self.root / "missing.joblib")},
            "projects": {"existing": {"repo_path": str(self.root)}},
        }), encoding="utf-8")
        spec = importlib.util.spec_from_file_location("workspace_server_add", PROJECT_ROOT / "workspace" / "server.py")
        server = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(server)
        self.app = server.WorkspaceApp(server.load_integration_config(self.config_path))
        self.source = self.root / "plain_src"
        (self.source / "shop").mkdir(parents=True)
        (self.source / "shop" / "pricing.py").write_text("def line_total(q, p):\n    return q * p\n", encoding="utf-8")
        (self.source / "shop" / "__pycache__").mkdir()
        (self.source / "shop" / "__pycache__" / "x.pyc").write_bytes(b"\0")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    @unittest.skipIf(shutil.which("git") is None, "git is not installed")
    def test_plain_folder_gets_a_git_copy_and_a_config_entry(self) -> None:
        before = sorted(p.relative_to(self.source).as_posix() for p in self.source.rglob("*"))
        result = self.app.add_project("demo/small-shop", f'"{self.source}"', "Small Shop", git_copy=True)

        copy = Path(result["repo_path"])
        self.assertTrue(result["git_copy"])
        self.assertEqual(result["python_files"], 1)
        self.assertTrue((copy / ".git").is_dir())
        self.assertTrue((copy / "shop" / "pricing.py").is_file())
        self.assertFalse((copy / "shop" / "__pycache__").exists(), "caches are not copied")
        status = subprocess.run(["git", "status", "--porcelain"], cwd=copy, capture_output=True, text=True)
        self.assertEqual(status.stdout.strip(), "", "the copy is fully committed")
        self.assertEqual(sorted(p.relative_to(self.source).as_posix() for p in self.source.rglob("*")), before,
                         "the original folder is not modified")
        self.assertFalse((self.source / ".git").exists())

        saved = json.loads(self.config_path.read_text(encoding="utf-8"))["projects"]
        self.assertEqual(saved["demo/small-shop"]["repo_path"], copy.as_posix())
        self.assertEqual(saved["demo/small-shop"]["source_path"], self.source.resolve().as_posix())
        self.assertIn("existing", saved)
        self.assertTrue(Path(str(self.config_path) + ".bak").is_file())
        self.assertIn("demo/small-shop", self.app.config.projects)

    def test_without_git_copy_the_folder_is_used_as_is(self) -> None:
        result = self.app.add_project("plain", str(self.source), git_copy=False)
        self.assertFalse(result["git_copy"])
        self.assertFalse(result["is_git"])
        saved = json.loads(self.config_path.read_text(encoding="utf-8"))["projects"]["plain"]
        self.assertEqual(saved["repo_path"], self.source.resolve().as_posix())
        self.assertNotIn("source_path", saved)

    def test_rejects_bad_input_without_touching_the_config(self) -> None:
        original = self.config_path.read_text(encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "已經存在"):
            self.app.add_project("existing", str(self.source), git_copy=False)
        with self.assertRaisesRegex(ValueError, "找不到資料夾"):
            self.app.add_project("new", str(self.root / "missing"), git_copy=False)
        with self.assertRaisesRegex(ValueError, "專案名稱"):
            self.app.add_project("   ", str(self.source), git_copy=False)
        self.assertEqual(self.config_path.read_text(encoding="utf-8"), original)
        self.assertFalse(Path(str(self.config_path) + ".bak").exists())


if __name__ == "__main__":
    unittest.main()
