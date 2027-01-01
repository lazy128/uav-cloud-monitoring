"""Offline AWS adapter tests. No network or Docker mutations."""
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "infra/v2"))
import release


class Promotion(unittest.TestCase):
    def simulate(self, fail):
        tasks = {"uav-backend-worker": "worker", "uav-backend-api": "api"}
        writes = []

        def fake(*args):
            op = args[1]
            if op == "get-distribution":
                return {"Distribution": {"DomainName": "example.net", "DistributionConfig":
                        {"Origins": {"Items": [{"DomainName": "site.s3.example"}]}}}}
            if op == "describe-services":
                return {"services": [{"desiredCount": 2, "taskDefinition": tasks[args[-1]]}]}
            if op == "describe-task-definition":
                return {"taskDefinition": {"containerDefinitions": [{"name": "backend-" + args[-1]}]}}
            if op == "register-task-definition":
                return {"taskDefinition": {"taskDefinitionArn": "new"}}
            if op == "update-service":
                name, rev = args[-3], args[-1]
                tasks[name] = rev
                if fail == "ecs" and name.endswith("api") and rev == "new":
                    tasks[name] = "rolled-back"
            if op == "create-invalidation":
                return {"Invalidation": {"Id": "test"}}
            return {}

        env = dict(PROJECT="demo", SITE_BUCKET="site", DISTRIBUTION="test", REGISTRY="registry", GITHUB_SHA="tag")
        with patch.dict(os.environ, env), patch.object(release, "aws", fake), \
                patch.object(release, "run", lambda *args: writes.append(args)), \
                patch.object(release, "verify", side_effect=[None, None, RuntimeError("web"), None] if fail == "web" else None):
            if fail:
                with self.assertRaises(RuntimeError):
                    release.promote()
                self.assertEqual(list(tasks.values()), ["worker", "api"])
                if fail == "web":
                    self.assertEqual(len([a for a in writes if "s3://site/index.html" in a]), 3)
            else:
                release.promote()
                self.assertEqual(list(tasks.values()), ["new", "new"])

    def test_stable_wrong_revision(self):
        self.simulate("ecs")

    def test_failed_web(self):
        self.simulate("web")

    def test_success(self):
        self.simulate(None)


if __name__ == "__main__":
    unittest.main()
