"""Promote a tested SHA and compensate failed releases. No credentials on disk."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "ops"))
from smoke import verify


def run(*args):
    return subprocess.run(args, check=True, stdout=subprocess.PIPE, text=True).stdout.strip()


def aws(*args):
    return json.loads(run("aws", *args, "--output", "json") or "{}")


def promote():
    if not __debug__:
        raise RuntimeError("Smoke assertions must be enabled")
    project, bucket, distribution, registry, tag = (
        os.environ[k] for k in ("PROJECT", "SITE_BUCKET", "DISTRIBUTION", "REGISTRY", "GITHUB_SHA"))
    cluster = project + "-cluster"
    services = ["uav-backend-worker", "uav-backend-api"]
    repo = project + "-backend"
    image = f"{registry}/{repo}:{tag}"
    cdn = aws("cloudfront", "get-distribution", "--id", distribution)["Distribution"]
    origins = cdn["DistributionConfig"]["Origins"]["Items"]
    if not any(o["DomainName"].startswith(bucket + ".s3.") for o in origins):
        raise ValueError("Unexpected origin bucket")
    base = "https://" + cdn["DomainName"]
    verify(base)

    def current(service):
        response = aws("ecs", "describe-services", "--cluster", cluster, "--services", service)
        svc, = response["services"]
        if svc["desiredCount"] < 1:
            raise ValueError("Inactive service")
        return svc["taskDefinition"]

    def change(service, arn):
        aws("ecs", "update-service", "--cluster", cluster, "--service", service, "--task-definition", arn)
        run("aws", "ecs", "wait", "services-stable", "--cluster", cluster, "--services", service)
        if current(service) != arn:
            raise RuntimeError("Stable on a different revision: " + service)
        print(service, arn.split("/")[-1], flush=True)

    def invalidate():
        item = aws("cloudfront", "create-invalidation", "--distribution-id", distribution,
                   "--paths", "/*")["Invalidation"]
        run("aws", "cloudfront", "wait", "invalidation-completed", "--distribution-id",
            distribution, "--id", item["Id"])

    old = {s: current(s) for s in services}
    touched, published = [], False
    url = f"s3://{bucket}/"
    with tempfile.TemporaryDirectory() as folder:
        prior = str(Path(folder) / "index.html")
        run("aws", "s3", "cp", url + "index.html", prior)
        try:
            aws("ecr", "describe-images", "--repository-name", repo, "--image-ids", "imageTag=" + tag)
        except subprocess.CalledProcessError:
            run("docker", "tag", "uav-release", image)
            run("docker", "push", image)
        try:
            for service in services:
                task = aws("ecs", "describe-task-definition", "--task-definition", old[service])["taskDefinition"]
                for field in ("taskDefinitionArn", "revision", "status", "requiresAttributes",
                              "compatibilities", "registeredAt", "registeredBy", "deregisteredAt"):
                    task.pop(field, None)
                target, = [c for c in task["containerDefinitions"] if c["name"] == service[4:]]
                target["image"] = image
                path = Path(folder) / "task.json"
                path.write_text(json.dumps(task))
                arn = aws("ecs", "register-task-definition", "--cli-input-json",
                          "file://" + str(path))["taskDefinition"]["taskDefinitionArn"]
                touched.append(service)
                change(service, arn)
            verify(base)
            run("aws", "s3", "sync", "apps/frontend/dist/", url, "--exclude", "index.html")
            published = True
            run("aws", "s3", "cp", "apps/frontend/dist/index.html", url + "index.html",
                "--cache-control", "no-cache")
            invalidate()
            verify(base)
        except Exception:
            errors = []
            for service in reversed(touched):
                try:
                    change(service, old[service])
                except Exception as error:
                    errors.append(str(error))
            if published:
                try:
                    run("aws", "s3", "cp", prior, url + "index.html", "--cache-control", "no-cache")
                    invalidate()
                except Exception as error:
                    errors.append(str(error))
            if errors:
                print("Manual recovery required", errors, old, file=sys.stderr)
            else:
                print("Prior revisions restored", old, file=sys.stderr)
                verify(base)
            raise


if __name__ == "__main__":
    promote()
