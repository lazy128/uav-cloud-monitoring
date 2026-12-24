# Thực nghiệm trên AWS ECS Fargate

Đo ngày 17/12/2026 tại Sydney (`ap-southeast-2`) với backend và simulator từ commit `cdd4fa5`. Cụm thử nghiệm chạy ECS Fargate (0,25 vCPU, 512 MiB/task), EC2 `t3.small` với EMQX 5.8.0 và simulator, RDS PostgreSQL 16.13, ElastiCache Redis 7.1.0 và S3. Phép đo dùng địa chỉ riêng trong VPC và AWS Systems Manager (SSM). ALB và CloudFront nằm ngoài phạm vi. [Cấu hình đã đo](environment.json)

## Hai lượt đo

| Lượt và tải | Giờ đo (UTC+7) | Worker | Nhận (bản tin/s) | Ghi (hàng/s) | p95 ghi lô (ms) | Nguồn |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| Lượt đầu · 5 UAV | 21:08:36–21:10:41 | 2 | 5,02 | 5,01 | 4,94 | [Tóm tắt](baseline/summary.json) · [SSM](baseline/raw.json) |
| Lượt đầu · 50 UAV | 21:12:53–21:14:58 | 2 | 485,15 | 484,88 | 9,90 | [Tóm tắt](stress/summary.json) · [SSM](stress/raw.json) |
| Lượt riêng · 50 UAV, sau co giãn | 22:46:44–22:48:48 | 4 | 486,71 | 486,37 | 13,91 | [Tóm tắt](stress-scaled/summary.json) · [SSM](stress-scaled/raw.json) |

Cửa sổ thực tế khoảng 125,4 giây ở lượt đầu và 124,0–124,1 giây ở lượt riêng. Hai lần thu thập `/metrics` trên từng task cho hiệu bộ đếm và histogram ghi lô. Tốc độ toàn dịch vụ là tổng tốc độ từng task sau khi chia hiệu bộ đếm cho thời gian quan sát của task đó. Ba cửa sổ đều ghi hiệu 0 cho bộ đếm loại bản tin ở worker và lỗi ghi lô. Các bộ đếm phản ánh những sự kiện được worker quan sát trong cửa sổ đo. Bốn task phân bố trên ba vùng sẵn sàng nhận **121,43–122,33 bản tin/s mỗi task**.

Lượt riêng bật tải cao vào khoảng **22:35:06 (UTC+7)**. Target Tracking với mục tiêu CPU 45% tăng từ 2 lên 3 worker trong khoảng **22:41:43–22:42:16**, rồi tăng lên 4 trong khoảng **22:43:43–22:44:18**. API giữ 2 task. Mức CPU worker quan sát được là **53,8–54,9%** với 2 task và **40,0–40,5%** với 4 task. [Hoạt động Auto Scaling](worker-scaling-activities.json) · [CloudWatch](cloudwatch-metrics.json) · [Mốc bắt đầu tải](extended.json)

## Phép đo bổ sung

- EC2 chạy broker gửi HTTP trực tiếp tới một task API riêng. Mỗi endpoint nhận 200 yêu cầu tuần tự ở mỗi tải, tổng cộng **1.600 yêu cầu với 0 lỗi**. [Dữ liệu API](extended.json)
- Lệnh `FORMATION_SYNC` cho 50 UAV có phản hồi API sau **73,44 ms**. Trích xuất `STRESS-001` lưu **8.447 điểm** lên S3 trong **413,2 ms**. S3 xác nhận mã hóa phía máy chủ `AES256`. [Phép đo và kiểm tra S3](extended.json)
- Khi dừng một worker dưới tải 50 UAV, task thay thế đạt `RUNNING` sau **31,05 giây**. Ba task còn lại ghi nhận 30.420 bản tin nhận, 30.454 hàng ghi và hiệu bộ đếm loại bản tin cùng lỗi ghi lô đều bằng 0. Số nhận và số ghi đến từ hai giai đoạn khác nhau của đường xử lý. [Dữ liệu sự cố](extended.json)
- Kiểm tra sau dọn dẹp lúc **00:17 ngày 18/12/2026 (UTC+7)** ghi nhận 0 tài nguyên thử nghiệm còn lại trong Terraform và các loại tài nguyên AWS đã kiểm tra. [Xác nhận dọn dẹp](cleanup.json)

## Đo lại thông lượng

Dùng môi trường AWS thử nghiệm tại `ap-southeast-2` với ECS worker đã chạy và simulator đã ổn định ở tải cần đo. Khai báo Terraform ở `infra/terraform/` mô tả hạ tầng dự án, gồm cả tầng phân phối web. Để lặp phạm vi đo này, dùng đường truy cập nội bộ và một EC2 đã đăng ký SSM trong cùng VPC, có thể đọc cổng `8000` của các worker qua IP riêng.

Trên Windows, [script thu thập](../../collect_aws.py) gọi AWS CLI trong distro WSL được chọn. Dùng profile có quyền xem ECS, EC2 và chạy lệnh đọc chỉ số qua SSM trên EC2 thử nghiệm. Từ thư mục gốc của repo, thay các giá trị mẫu bằng thông tin của cụm thử nghiệm.

```powershell
python experiments/collect_aws.py --distribution Ubuntu --profile ten-profile-thu-nghiem `
  --region ap-southeast-2 --account-id ID_TAI_KHOAN_THU_NGHIEM `
  --cluster TEN_CUM_THU_NGHIEM --instance-id ID_EC2_SSM `
  --expected-workers 2 --scenario baseline-5-uavs-1hz `
  --output-dir experiments/.run/recheck-aws-baseline
```

Dùng `--scenario stress-50-uavs-10hz` cho tải 50 UAV và đặt `--expected-workers` theo số task ổn định mong đợi. Mỗi lượt ghi vào thư mục mới. Script đối chiếu danh sách task, dấu thời gian khởi động tiến trình và các bộ đếm giữa hai lần thu thập.
