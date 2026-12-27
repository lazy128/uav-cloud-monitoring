# Deployment record · 855c97b

[GitHub Actions run 7](https://github.com/lazy128/uav-cloud-monitoring/actions/runs/52147970610) · [Deployment job](https://github.com/lazy128/uav-cloud-monitoring/actions/runs/52147970610/job/161252334517) · [Reproduce](../../infra/kind/) · [Screenshots](https://lazy128.github.io/uav-cloud-notes/#cd-k8s)

On 28 December 2026 (UTC+7), a push to main triggered five prerequisite jobs and a Kubernetes deployment. Total duration was 3 min 24 s, including 2 min 26 s in the deployment job. The four log files are the original stdout files downloaded from the job artifact. They capture checkpoints, not continuous monitoring.

![Successful workflow](workflow.png)

## Kubernetes placement

[Node status](nodes.log) · [Deployment output](deploy.log) · [Evictions and replacement pods](drain.log)

~~~text
NAME                      STATUS   ROLES           AGE   VERSION
uav-stage-control-plane   Ready    control-plane   23s   v1.34.0
uav-stage-worker          Ready    <none>          14s   v1.34.0
uav-stage-worker2         Ready    <none>          14s   v1.34.0

Before maintenance
backend     2/2 Ready    uav-stage-worker  uav-stage-worker2
frontend    2/2 Ready    uav-stage-worker  uav-stage-worker2
node/uav-stage-worker cordoned
node/uav-stage-worker drained
After drain
backend     2/2 Ready    uav-stage-worker2  uav-stage-worker2
frontend    2/2 Ready    uav-stage-worker2  uav-stage-worker2
HTTP 200   MQTT -> Redis -> FastAPI -> Nginx   CD-28745d7232
node/uav-stage-worker uncordoned
After rebalancing
backend     2/2 Ready    uav-stage-worker  uav-stage-worker2
frontend    2/2 Ready    uav-stage-worker  uav-stage-worker2
HTTP 200   MQTT -> Redis -> FastAPI -> Nginx   CD-b88a066df4
~~~

The first worker was deliberately drained. Redis, Mosquitto and MinIO stayed on worker2. No data node was failed. These observations cannot be used as a zero-downtime measurement.

## Rejected revision

[Rollback output](rollback.log) · [Release script](../../infra/kind/deploy.sh)

~~~text
Healthy backend revision 1. Testing a failing readiness probe.
Rollback verified: revision 1 restored as 3
NAME           READY   UP-TO-DATE   AVAILABLE   AGE
backend        2/2     2            2           51s
dependencies   1/1     1            1           88s
frontend       2/2     2            2           46s
HTTP 200   MQTT -> Redis -> FastAPI -> Nginx   CD-18a1886373
MinIO      flight log written and listed
HTTP 401   command without operator token rejected
~~~

The failed readiness check was intentional. The script restored the previous backend template and checked the active revision. The final HTTP 401 is the expected result for a command without an operator token.

## Separate local replay

The [local pod listing](local-fleet.txt) includes the optional fleet simulator used in the dashboard screenshot. The hosted job ran short-lived telemetry checks and did not run the five-UAV simulator.
