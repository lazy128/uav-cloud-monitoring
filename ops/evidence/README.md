# Local verification · 1 January 2027

These results belong to the personal extension of the UAV Cloud Computing assignment. Do not attribute them to ECS or to the separate 50-UAV benchmark.

| Exercise | Observation |
|---|---|
| [HTTP read workload](k6.txt) | 602 requests, 0 failed, p95 33.74 ms, 301 fresh fleet checks, no dropped iterations in 60 seconds |
| [Prometheus to Alertmanager to webhook](alerts.json) | Synthetic drill delivered both firing and resolved. Local inbox only |
| [Loki label query](loki.json) | Queried backend, frontend and simulator after ingestion. Source is the local Compose stack |
| [Database restore](restore.txt) | Restored 27,564 rows covering five UAVs in a disposable TimescaleDB 2.17.2 PostgreSQL 16 container. Full archive was made during ongoing ingestion, so the live DB continues to grow |
| [Two brokers and streaming replication](ha.txt) | Cross-node QoS 1 message, new connection through HAProxy after broker loss and PostgreSQL write after manual promotion |
| [Helm rehearsal](helm.txt) | Three kind nodes, two application replicas per deployment, upgrade to one, rollback to revision 1 as revision 3, smoke tests before and after. A client disconnect warning was printed around the short-lived MQTT publisher. Both unique messages were observed by the API |
| [Local API](smoke.txt) | Nginx, ready, five advancing timestamps, history, object listing, invalid demo request rejected with 422 |
| [Checks](checks.txt) | Python backend, release adapter doubles and Terraform mock plans. No AWS credentials used |
| [Cost scenarios](cost.txt) | Modeled Sydney infrastructure subtotal. See [assumptions](../README.md) |

The test scripts remove the temporary failover containers, isolated restore database and kind cluster. No real flight commands were required. No live AWS v2 deployment or GitHub-to-ECS run is claimed.
