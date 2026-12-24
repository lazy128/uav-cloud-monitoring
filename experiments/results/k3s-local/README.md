# Thực nghiệm IaaS trên K3s cục bộ

Đo ngày 17/12/2026 trên một nút K3s `v1.35.5+k3s1` (amd64), k3d 5.9.0 và Docker Desktop Engine 29.1.3. Máy chạy Intel Core i7-12700H (14 nhân, 20 luồng), RAM 15,64 GiB. Máy ảo Docker có 20 CPU logic và khoảng 7,57 GiB RAM dùng chung.

Backend và simulator dựng từ commit `cdd4fa5`. Cụm dùng EMQX 5.8.0 (2 pod), Redis 7, TimescaleDB 2.17.2 trên PostgreSQL 16, MinIO và Prometheus 2.52.0. Cấu hình Kustomize chọn một StatefulSet TimescaleDB (`04-timescaledb.yaml`) và chuyển Service MQTT sang `ClusterIP`. Frontend, Ingress và Grafana nằm ngoài cấu hình chạy này.

## Dữ liệu đo

| Kịch bản | Giờ đo (UTC+7) | Worker / API | Worker nhận (bản tin/s) | DB ghi (hàng/s) | p95 ghi lô (ms) | Nguồn |
| --- | --- | :---: | ---: | ---: | ---: | --- |
| 5 UAV, lần đầu | 20:41:00–20:43:00 | 2 / 2 | 5,00 | 4,97 | 80,00 | [Tóm tắt](baseline/summary.json) · [Prometheus](baseline/raw.json) |
| 50 UAV | 20:44:10–20:46:10 | 5 / 2 | 484,51 | 484,06 | 9,60 | [Tóm tắt](stress/summary.json) · [Prometheus](stress/raw.json) · [Log simulator](stress-simulator.log) |
| 5 UAV, đo lại | 22:31:02–22:33:02 | 2 / 2 | 4,98 | 5,00 | 9,88 | [Prometheus và HPA](clean_baseline_and_hpa.json) |

Với hai cửa sổ đầu, phép đo bắt đầu sau 60 giây ổn định tải. Prometheus ghi đủ 25 mẫu cách nhau 5 giây và đếm các pod có `up=1`. Ba chỉ số trong bảng dùng toàn bộ cửa sổ 120 giây. Lần đo lại tải cơ sở đợi HPA về 2 worker rồi đợi thêm 30 giây. Trong lần đo lại, bộ đếm loại bản tin và lỗi ghi lô được tổng hợp với quy ước chuỗi trống tính là 0. Cửa sổ tải cao trong bảng ghi tốc độ nhận, tốc độ ghi và histogram ghi lô.

HPA của từng dịch vụ có giới hạn 2–5 pod và mục tiêu CPU 60% trên yêu cầu `100m`. Lượt theo dõi HPA đạt 5 worker `Ready` sau **54,7 giây** khi tăng tải và về 2 worker sau **109,2 giây** khi hạ tải. API giữ 2 pod. [Chuỗi HPA](clean_baseline_and_hpa.json)

Các phép đo bổ sung lưu trong [dữ liệu mở rộng](extended.json). Ở mỗi tải, pod API gửi 200 yêu cầu HTTP cho mỗi endpoint qua Service nội bộ, tổng cộng 1.600 yêu cầu với 0 lỗi. Phép đo Redis đọc 1.000 lần khóa `uav:latest:STRESS-006` cho từng tải, thu p95 0,39 / 0,58 ms. Sau khi xóa worker, pod thay thế `Ready` sau 7,40 giây. Bộ lấy mẫu ghi nhận khóa Redis vắng mặt 8 lần ở nhịp 50 ms. Sau khi xóa broker, pod thay thế `Ready` sau 23,77 giây. Một phép kiểm tra sau đó xác nhận cả hai broker đã gia nhập cụm.

## Đo lại thông lượng

Dùng context `kubectl` của cụm thử nghiệm, namespace `uav-system` và các manifest trong `infra/k8s/`. Nạp ảnh ứng dụng trước khi triển khai. Chọn các thành phần namespace, EMQX, Redis, MinIO, cấu hình và StatefulSet TimescaleDB, backend, HPA, simulator và Prometheus.

Trong một terminal, thay giá trị `$ctx` bằng tên context cụm thử nghiệm và mở cổng Prometheus.

```powershell
$ctx = 'context-cum-thu-nghiem'
kubectl --context $ctx -n uav-system port-forward svc/prometheus 9090:9090
```

Trong terminal khác, đặt cùng `$ctx` rồi chạy từng tải. [Script thu thập](../../collect_k3s.py) xuất `raw.json` và `summary.json` vào thư mục mới.

```powershell
$ctx = 'context-cum-thu-nghiem'
kubectl --context $ctx -n uav-system set env deploy/uav-simulator SIMULATOR_MODE=fleet NUM_UAVS=5 PUBLISH_INTERVAL=1.0
kubectl --context $ctx -n uav-system rollout status deploy/uav-simulator
python experiments/collect_k3s.py --scenario baseline-5-uavs-1hz --output-dir experiments/.run/recheck-baseline

kubectl --context $ctx -n uav-system set env deploy/uav-simulator SIMULATOR_MODE=stress NUM_UAVS=50 PUBLISH_INTERVAL=0.1
kubectl --context $ctx -n uav-system rollout status deploy/uav-simulator
python experiments/collect_k3s.py --scenario stress-50-uavs-10hz --output-dir experiments/.run/recheck-stress
```
