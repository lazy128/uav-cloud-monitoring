# UAV staging on three Kubernetes nodes

[Full-size diagram](kind-k8s.svg) · [Excalidraw source](kind-k8s.excalidraw) · [Deployment job](../../.github/workflows/checks.yml) · [Runs](https://github.com/lazy128/uav-cloud-monitoring/actions/workflows/checks.yml) · [Illustrated notes](https://lazy128.github.io/uav-cloud-notes/#cd-k8s)

![Kubernetes 3-node kind cluster topology and pod placement](kind-k8s.png)

On a push to main, the staging job waits for the backend, frontend, Terraform and both container jobs. It builds the checked commit, tags both application images with the Git SHA and loads them directly into the two kind workers. A pull request cannot trigger staging. No AWS role, persistent cluster or self-hosted runner is required.

| Component | Placement | Check |
| --- | --- | --- |
| Control plane | One kind node | All three nodes must report Ready |
| Nginx and React | Two frontend pods | HTTP response contains the dashboard title |
| FastAPI | Two backend pods in combined API and consumer mode | A new MQTT message must appear at the correct altitude through Nginx and /api/uavs |
| Mosquitto, Redis, MinIO | One pod on worker2 | Read back a new telemetry ID, write and list a flight log |
| Command API | Via Nginx | A request without an operator token must return 401 |

All nodes are Docker containers on **one host**. This is a disposable deployment target. It exercises scheduling across nodes and planned maintenance. It cannot establish physical host redundancy, database failover, continuous availability or AWS deployment. The data pod is a single point of failure. MQTT accepts anonymous clients inside this isolated cluster. Keep the services internal. Do not deploy these lab manifests to a shared cluster.

## What fails the pipeline?

1. [deploy.sh](deploy.sh) applies both Deployments with zero unavailable pods during updates. It checks image tags, waits for rollout and runs [smoke.py](smoke.py). Failed updates attempt to restore the previously recorded revisions. A fresh cluster has no preceding revision on its first install.
2. [drain.sh](drain.sh) checks one pod of each app on each worker. It drains only the worker without data. The two disruption budgets require at least one available replica per application during voluntary eviction. After both pairs become ready on worker2, the same smoke test runs again. Uncordoning does not move pods, so the script requests budget-aware evictions and verifies the final placement.
3. [rollback.sh](rollback.sh) deliberately points a new backend revision at a missing readiness URL. The rollout must time out. The deployment script must revert the template. The job verifies the new revision number, correct probe, original image and another fresh telemetry sample.
4. GitHub Actions publishes the observations in the job summary, retains logs for 14 days and removes the cluster in a cleanup step. Checkov and Trivy remain advisory.

## Reproduce on Linux x86-64 or WSL

Use a clean checkout with Docker, kubectl, Bash, Python 3, curl and OpenSSL. Use a new shell and confirm the name `uav-stage` is free. The installer downloads [kind v0.30.0](https://github.com/kubernetes-sigs/kind/releases/tag/v0.30.0) into the temporary directory and verifies its checksum. Run from the repository root.

```bash
stage_dir=$(mktemp -d)
export KUBECONFIG="$stage_dir/config" PATH="$stage_dir:$PATH"
bash infra/kind/kind.sh "$stage_dir"
bash infra/kind/create.sh
bash infra/kind/bootstrap.sh
tag=$(git rev-parse HEAD)
for app in backend frontend; do
  docker build -t "uav-$app:$tag" "apps/$app"
done
kind load docker-image --name uav-stage --nodes uav-stage-worker,uav-stage-worker2 \
  "uav-backend:$tag" "uav-frontend:$tag"
bash infra/kind/deploy.sh "$tag"
bash infra/kind/drain.sh
bash infra/kind/rollback.sh "$tag"
```

## Optional live fleet

Run after the drills. The short-lived CD samples expire from the map after five minutes. The simulator publishes five UAVs. Only the local browser needs access to the frontend.

```bash
docker build -t "uav-simulator:$tag" apps/simulator
kind load docker-image --name uav-stage --nodes uav-stage-worker,uav-stage-worker2 "uav-simulator:$tag"
kubectl --context kind-uav-stage -n uav-stage run fleet --image="uav-simulator:$tag" \
  --image-pull-policy=Never --env=MQTT_BROKER_HOST=dependencies --env=MQTT_BROKER_PORT=1883 \
  --env=MQTT_TLS_ENABLED=false --env=NUM_UAVS=5 --env=SIMULATOR_MODE=fleet \
  --overrides='{"spec":{"automountServiceAccountToken":false}}'
kubectl --context kind-uav-stage -n uav-stage port-forward --address=127.0.0.1 service/frontend 18501:8501
```

Open http://127.0.0.1:18501 and stop forwarding with Ctrl+C. Delete only the temporary cluster you created, including after a failed test.

```bash
kind delete cluster --name uav-stage
```
