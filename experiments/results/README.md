# Kết quả thực nghiệm UAV trên K3s và AWS

Các phép đo ngày 17/12/2026 dùng backend và simulator dựng từ commit `cdd4fa5`. Môi trường IaaS là cụm K3s một nút trên máy cục bộ. Môi trường AWS là ECS Fargate tại Sydney (`ap-southeast-2`), đo qua mạng nội bộ với API, worker, EMQX, RDS, ElastiCache và S3. ALB và CloudFront nằm ngoài phạm vi phép đo.

## Thông lượng và độ trễ ghi lô

Tải cơ sở gồm 5 UAV phát mỗi giây, tương ứng 5 bản tin/s danh định. Tải cao gồm 50 UAV phát mỗi 0,1 giây, tương ứng 500 bản tin/s danh định.

| Môi trường và tải | Cửa sổ (s) | Worker / API | Worker nhận (bản tin/s) | DB ghi (hàng/s) | p95 ghi lô (ms) | Nguồn |
| --- | ---: | :---: | ---: | ---: | ---: | --- |
| K3s · 5 UAV, lần đo lại | 120 | 2 / 2 | 4,98 | 5,00 | 9,88 | [Prometheus và HPA](k3s-local/clean_baseline_and_hpa.json) |
| AWS · 5 UAV, lượt đầu | 125,4 | 2 / 2 | 5,02 | 5,01 | 4,94 | [Tóm tắt](aws-sydney/baseline/summary.json) · [Dữ liệu gốc](aws-sydney/baseline/raw.json) |
| K3s · 50 UAV | 120 | 5 / 2 | 484,51 | 484,06 | 9,60 | [Tóm tắt](k3s-local/stress/summary.json) · [Dữ liệu gốc](k3s-local/stress/raw.json) |
| AWS · 50 UAV, hai worker ở lượt đầu | 125,4 | 2 / 2 | 485,15 | 484,88 | 9,90 | [Tóm tắt](aws-sydney/stress/summary.json) · [Dữ liệu gốc](aws-sydney/stress/raw.json) |
| AWS · 50 UAV, bốn worker ở lượt riêng | 124,0–124,1 | 4 / 2 | 486,71 | 486,37 | 13,91 | [Tóm tắt](aws-sydney/stress-scaled/summary.json) · [Dữ liệu gốc](aws-sydney/stress-scaled/raw.json) |

K3s dùng tốc độ và histogram Prometheus trên cửa sổ 120 giây. AWS lấy hiệu bộ đếm giữa hai lần thu thập trên từng task và tổng hợp histogram. p95 là ước lượng thời gian ghi một lô vào cơ sở dữ liệu. Lần đo tải cơ sở đầu tiên trên K3s có p95 **80,00 ms**. Lần đo lại có **9,88 ms**. Nguyên nhân chênh lệch chưa được kiểm chứng bằng phép đo riêng. [Lần đầu](k3s-local/baseline/summary.json) · [Lần đo lại](k3s-local/clean_baseline_and_hpa.json)

Trong ba cửa sổ AWS, bộ đếm bản tin bị loại ở worker và lỗi ghi lô đều tăng 0. Tốc độ nhận và tốc độ ghi được đo ở hai điểm khác nhau trên đường xử lý. Tính tỷ lệ thất lạc MQTT đầu cuối cần đối soát với số bản tin phía phát xác nhận.

## Co giãn

- K3s đạt 5 worker `Ready` sau **54,7 giây**, từ 2 worker ban đầu ở tải cao. Khi hạ tải, worker quay về 2 pod sau **109,2 giây**. API giữ 2 pod. [Chuỗi HPA và số pod](k3s-local/clean_baseline_and_hpa.json)
- Trong lượt riêng trên AWS, ECS tăng **2 → 3 → 4 worker**. Bước đầu bắt đầu khoảng **6 phút 36 giây** sau mốc bật tải và hoàn tất trong **32,9 giây**. Bước tiếp theo hoàn tất trong **34,9 giây**. API giữ 2 task. [Hoạt động Auto Scaling](aws-sydney/worker-scaling-activities.json) · [CloudWatch](aws-sydney/cloudwatch-metrics.json)

## Độ trễ API và lưu trữ

Mỗi tổ hợp môi trường và tải có 200 yêu cầu HTTP tuần tự cho từng endpoint. Bốn endpoint trên hai môi trường và hai mức tải tạo thành **3.200 yêu cầu, 0 lỗi quan sát được**. Thời gian tính từ trước khi gửi đến lúc đọc hết thân phản hồi. K3s đo từ pod API qua Service nội bộ. AWS đo từ EC2 chạy broker đến địa chỉ riêng của một task API. `/history` dùng khoảng truy vấn mặc định, với dữ liệu tích lũy riêng ở mỗi môi trường. [K3s](k3s-local/extended.json) · [AWS](aws-sydney/extended.json)

| Endpoint | K3s · 5 UAV p50 / p95 (ms) | K3s · 50 UAV p50 / p95 (ms) | AWS · 5 UAV p50 / p95 (ms) | AWS · 50 UAV p50 / p95 (ms) |
| --- | ---: | ---: | ---: | ---: |
| `GET /api/uavs` | 8,30 / 19,90 | 11,82 / 33,38 | 9,64 / 36,51 | 15,49 / 74,10 |
| `GET /api/uavs/{id}/path` | 3,66 / 6,45 | 5,16 / 16,24 | 7,51 / 63,25 | 7,93 / 96,71 |
| `GET /api/uavs/{id}/history` | 13,04 / 29,99 | 78,03 / 109,86 | 8,91 / 99,44 | 105,64 / 302,40 |
| `GET /health/ready` | 8,12 / 35,32 | 11,37 / 50,42 | 12,99 / 102,58 | 13,50 / 103,92 |

K3s đo 1.000 lượt `HGETALL` trên cùng khóa `uav:latest:STRESS-006` ở mỗi mức tải, thu p95 **0,39 / 0,58 ms**. AWS ghi nhận `EngineCPUUtilization` của ElastiCache ở mức **4,4–5,7%** dưới tải cao. [K3s](k3s-local/extended.json) · [CloudWatch](aws-sydney/cloudwatch-metrics.json)

Trích xuất `STRESS-001` lên MinIO mất **220,1 ms** cho **17.233 điểm** (2.372.747 byte). Trích xuất lên S3 mất **413,2 ms** cho **8.447 điểm** (1.163.052 byte). Hai lượt có kích thước dữ liệu khác nhau. [MinIO](k3s-local/extended.json) · [S3](aws-sydney/extended.json)

## Sự cố và dọn tài nguyên

| Kịch bản ở tải 50 UAV | Mốc phục hồi | Quan sát đường ghi |
| --- | --- | --- |
| Xóa pod worker giữ khóa trên K3s | Pod mới `Ready` sau **7,40 s** | 25.245 hàng trong 54 ô một giây, bằng **97,08%** mức kỳ vọng theo tốc độ trước sự cố. |
| Xóa pod EMQX trên K3s | Pod mới `Ready` sau **23,77 s**, sau đó kiểm tra lại thành viên cụm | Có một ô 0 hàng. Ghi 24.500 hàng trong 52 ô, bằng **96,78%** mức kỳ vọng. |
| Dừng một ECS worker trên AWS | Task thay thế `RUNNING` sau **31,05 s** | Ba task còn lại ghi nhận 30.420 bản tin nhận, 30.454 hàng ghi. Bộ đếm loại bản tin và lỗi ghi lô đều tăng 0. |

K3s dùng các ô một giây đã quan sát đầy đủ, loại phần đuôi ngoài lúc truy vấn và ô cuối đang dở. Mức kỳ vọng là tốc độ ghi trước sự cố nhân số ô đã chọn. AWS đo bộ đếm của các task còn chạy. [Dữ liệu sự cố K3s](k3s-local/extended.json) · [Dữ liệu sự cố AWS](aws-sydney/extended.json)

Kiểm tra dọn dẹp lúc **00:17 ngày 18/12/2026 (UTC+7)** ghi nhận 0 tài nguyên thử nghiệm còn lại trong Terraform và các loại tài nguyên AWS đã kiểm tra. [Xác nhận dọn dẹp](aws-sydney/cleanup.json)

- [Môi trường và cách đo lại K3s](k3s-local/README.md)
- [Môi trường và cách đo lại AWS](aws-sydney/README.md)
