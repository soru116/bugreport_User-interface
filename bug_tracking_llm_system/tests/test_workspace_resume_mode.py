"""A server restart resumes an interrupted ticket in the mode it was started with (全自動／半自動)."""

from __future__ import annotations

import importlib.util
import json
import tempfile
import threading
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
WORKSPACE_ROOT = PROJECT_ROOT.parent
SMOKE_REPO = PROJECT_ROOT / "tests" / "fixtures" / "smoke_repo"


def _has(*modules: str) -> bool:
    return all(importlib.util.find_spec(name) is not None for name in modules)


@unittest.skipUnless(_has("numpy", "sklearn", "requests"), "workspace server needs numpy, scikit-learn, requests")
class ResumeModeTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        config_path = root / "integration_config.json"
        config_path.write_text(json.dumps({
            "workspace_root": str(WORKSPACE_ROOT), "store_dir": str(root / "store"),
            "priority": {"model_path": str(root / "missing.joblib")},
            "projects": {"smoke": {"repo_path": str(SMOKE_REPO)}},
        }), encoding="utf-8")
        spec = importlib.util.spec_from_file_location("workspace_server_resume", PROJECT_ROOT / "workspace" / "server.py")
        self.server = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.server)
        self.config = self.server.load_integration_config(config_path)

        def no_workers(app) -> None:  # keep submitted jobs in the queue so the test can inspect them
            app._queue, app._cv, app._avg = [], threading.Condition(), dict(app.DEFAULT_SECONDS)

        self.server.WorkspaceApp._start_worker = no_workers

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _restart_with(self, records: list[tuple[str, str, str, dict | None]]):
        app = self.server.WorkspaceApp(self.config)
        created = app.pipeline.import_raw([{"ticket_id": tid, "title": tid, "description": "x"} for tid, *_ in records],
                                          source="test", project="smoke")
        for record, (_, status, stage, options) in zip(created, records):
            def mutate(rec, status=status, stage=stage, options=options):
                rec["status"], rec["current_stage"] = status, stage
                if options is not None:
                    rec["run_options"] = options
            app.pipeline.store.update(record["key"], mutate)
        restarted = self.server.WorkspaceApp(self.config)  # same store: what a server restart sees
        return restarted, {r["ticket_id"]: r["key"] for r in created}

    def test_resumed_jobs_keep_the_automatic_mode(self) -> None:
        app, keys = self._restart_with([
            ("AUTO-RUN", "running", "duplicate", {"automatic": True, "automatic_target": "localization"}),
            ("AUTO-READY", "ready_to_continue", "", {"automatic": True, "automatic_target": "commit"}),
            ("AUTO-PATCH", "running", "patch", {"automatic": True, "automatic_target": "commit"}),
            ("SEMI-RUN", "running", "duplicate", {"automatic": False, "automatic_target": "commit"}),
            ("OLD-RUN", "running", "duplicate", None),
        ])
        jobs = {job["key"]: job for job in app._queue}
        auto = jobs[keys["AUTO-RUN"]]
        self.assertEqual((auto["kind"], auto.get("automatic"), auto.get("automatic_target")), ("full", True, "localization"))
        ready = jobs[keys["AUTO-READY"]]
        self.assertEqual((ready["kind"], ready.get("automatic")), ("after", True))
        patch = jobs[keys["AUTO-PATCH"]]
        self.assertEqual((patch["kind"], patch.get("automatic")), ("patch", True))
        self.assertFalse(jobs[keys["SEMI-RUN"]].get("automatic"))
        self.assertFalse(jobs[keys["OLD-RUN"]].get("automatic"), "tickets saved before run_options stay semi-automatic")

    def test_start_remembers_the_mode(self) -> None:
        app = self.server.WorkspaceApp(self.config)
        [record] = app.pipeline.import_raw([{"ticket_id": "S-1", "title": "t", "description": "d"}], source="test", project="smoke")
        self.assertTrue(app.start(record["key"], automatic=True, automatic_target="localization"))
        saved = app.pipeline.store.get(record["key"])["run_options"]
        self.assertEqual(saved, {"automatic": True, "automatic_target": "localization"})
        self.assertFalse(app.start(record["key"], automatic=False), "a busy ticket is not restarted")
        self.assertTrue(app.pipeline.store.get(record["key"])["run_options"]["automatic"], "and keeps its mode")


if __name__ == "__main__":
    unittest.main()
