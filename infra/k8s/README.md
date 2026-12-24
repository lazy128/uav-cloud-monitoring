# Hướng dẫn & Cấu trúc Triển khai Kubernetes (K3s)

Thư mục này chứa toàn bộ các tệp Kubernetes Manifests (`.yaml`) để triển khai hệ thống **UAV Monitoring** lên cụm **K3s** chỉ với một lệnh duy nhất.

> [!IMPORTANT]
> **Quy tắc chạy:** `docker compose` và cụm `K3s` không nên chạy đồng thời vì cả hai đều sử dụng các cổng dịch vụ của hệ thống. Hãy chạy `docker compose down` trước khi triển khai hoặc demo trên K3s.

---

## 1. Cấu trúc K3s Manifests

```text
infra/k8s/
├── 00-namespace.yaml          # Namespace uav-system
├── 01-emqx-broker.yaml        # EMQX HA Cluster (2 Nodes StatefulSet, Headless Service, Secret, ACL, TLS 8883)
├── 02-redis.yaml              # Redis 7 Hot Cache (--maxmemory 200mb, volatile-lru, probes)
├── 03-minio.yaml              # MinIO Cold Object Storage (Secret, PVC 5Gi, Recreate strategy)
├── 04-timescaledb.yaml       # TimescaleDB / PostgreSQL 16 Warm Storage (StatefulSet, PVC 5Gi, init.sql)
├── 04-backend.yaml            # Backend API (BACKEND_MODE=api) & Worker (BACKEND_MODE=worker) + Services
├── 05-frontend.yaml           # React + Nginx Frontend (2 Replicas, Stateless)
├── 06-traefik-ingress.yaml    # Traefik Ingress L7 (/, /api, /health — khong mo /metrics ra ngoai)
├── 07-hpa.yaml                # HPA v2 cho backend & backend-worker (2 -> 5 Pods, CPU > 60%, anti-flapping)
├── 08-simulator.yaml          # UAV Simulator Pod ket noi EMQX cong 8883 (One-way TLS + User/Pass)
└── 10-prometheus.yaml & 11-grafana.yaml         # Prometheus (RBAC, Pod/cAdvisor SD) & Grafana (Provisioned Dashboard + PVC 1Gi)
```

---

## 2. Build & Nạp Docker Images vào K3s (Tránh lỗi `ImagePullBackOff`)

Các manifest sử dụng 3 local images với `imagePullPolicy: IfNotPresent`:
- `cloud-computing-assignment-backend:latest`
- `cloud-computing-assignment-frontend:latest`
- `cloud-computing-assignment-uav-simulator:latest`

### Bước 1: Build và gắn tag chuẩn
```bash
docker compose build
docker tag cloud-computing-assignment-simulator:latest cloud-computing-assignment-uav-simulator:latest
```

### Bước 2: Nạp image vào K3s (tùy chế độ cài đặt K3s của máy)
- **Trường hợp 1 (K3s mặc định dùng `containerd` nội bộ):**
  ```bash
  docker save \
    cloud-computing-assignment-backend:latest \
    cloud-computing-assignment-frontend:latest \
    cloud-computing-assignment-uav-simulator:latest \
    | sudo k3s ctr images import -
  ```
- **Trường hợp 2 (K3s cài đặt với `--docker`):** K3s dùng chung Docker Engine nên không cần chạy `k3s ctr images import`.

---

## 3. Triển khai & Kiểm tra cụm K3s

```bash
# 1. Trien khai toan bo ha tang, ung dung va monitoring
kubectl apply -f infra/k8s/

# 2. Cho cac Pod san sang va kiem tra HPA
kubectl get pods,svc,pvc,hpa -n uav-system
```

Truy cập giao diện chính qua Traefik Ingress:
- **UAV Command Center (React):** `http://localhost/` (hoặc `http://127.0.0.1/`)
- **Backend Healthcheck:** `http://localhost/health/ready`

---

## 4. Truy cập công cụ Quản trị & Giám sát Nội bộ (`ClusterIP`)

Vì lý do bảo mật, `/metrics`, Prometheus, Grafana, MinIO Console và EMQX Dashboard không mở qua Traefik Ingress. Dùng `kubectl port-forward` khi cần kiểm tra hoặc demo:

```bash
# Grafana Dashboard (admin / admin) -> http://localhost:3001
kubectl port-forward -n uav-system svc/grafana 3001:3000

# Prometheus UI (Targets & PromQL) -> http://localhost:9090
kubectl port-forward -n uav-system svc/prometheus 9090:9090

# MinIO Console (demo-root-password-change-me / demo-root-password-change-me) -> http://localhost:9001
kubectl port-forward -n uav-system svc/minio 9001:9001

# EMQX Dashboard (admin / public) -> http://localhost:18083
kubectl port-forward -n uav-system svc/emqx-broker 18083:18083
```

---

## 5. Bảo mật EMQX HA Cluster & Điều khiển Simulator

### 5.1. Kiến trúc EMQX Cluster (2 Nodes)
- **Định danh ổn định:** `StatefulSet` dùng FQDN `emqx@$(POD_NAME).emqx-headless.uav-system.svc.cluster.local` + `srv` DNS discovery, giúp giữ nguyên Mnesia cluster và danh sách user trên PVC khi khởi động lại Pod.
- **Tách cổng & Xác thực:**
  - Cổng `8883` (`LoadBalancer` `emqx-broker-mqtt`): Bật **TLS 1 chiều** + **Username/Password**.
  - Cổng `1883` (`ClusterIP` `emqx-broker`): Dành cho Backend nội bộ, bật xác thực `uav-backend` từ `Secret/emqx-secret`.
- **Phân quyền ACL (`acl.conf`):**
  - `uav-backend`: subscribe `$share/workers/uav/+/telemetry` và `$share/workers/uav/+/status`; publish `uav/+/commands` và `swarm/+/commands`.
  - `uav-simulator` và từng `UAV-01..UAV-05`: publish `uav/+/telemetry`, `uav/+/status`; subscribe `uav/.../commands` và `swarm/+/commands`.

### 5.2. Chuyển chế độ Simulator & Kiểm thử HPA
```bash
# Xem log doan bay 5 UAV mac dinh
kubectl logs -n uav-system deploy/uav-simulator -f

# Bat Stress Test HPA (50 UAV, chu ky 0.1s -> ~500 msgs/s)
kubectl set env deploy/uav-simulator -n uav-system SIMULATOR_MODE=stress NUM_UAVS=50 PUBLISH_INTERVAL=0.1

# Quan sat HPA tu dong tang so Pod backend-worker tu 2 len 5
kubectl get hpa -n uav-system -w

# Dua ve che do doan bay 5 UAV binh thuong
kubectl set env deploy/uav-simulator -n uav-system SIMULATOR_MODE=fleet NUM_UAVS=5 PUBLISH_INTERVAL=1.0
```

### 5.3. Thêm một UAV mới qua EMQX Dashboard
1. Mở EMQX Dashboard tại `http://localhost:18083` (`admin` / `public`).
2. Vào **Access Control** -> **Authentication** -> chọn `password_based / built_in_database` -> tab **Users** -> **Add** (ví dụ `UAV-06` / `MatKhau123`).
3. Chạy giả lập kết nối vào cổng `8883`:
   ```bash
   python3 apps/simulator/simulate_uav.py --host localhost --port 8883 --tls --mode single --uav-id UAV-06 --password MatKhau123
   ```
