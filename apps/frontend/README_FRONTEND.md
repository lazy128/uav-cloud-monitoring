# UAV Monitoring – Frontend (React + Vite + Tailwind + Leaflet)

Giao diện điều hành và giám sát UAV thời gian thực, đóng gói thành container **Nginx stateless** lắng nghe cổng `8501`.

## Cấu trúc thư mục

```text
apps/frontend/
├── index.html
├── package.json
├── vite.config.ts
├── tsconfig.json
├── Dockerfile
├── docker/
│   ├── entrypoint.sh
│   └── nginx.conf.template
├── public/
│   ├── env.js
│   └── no_fly_zones.geojson
└── src/
    ├── api/client.ts
    ├── config.ts
    ├── hooks/
    ├── types/uav.ts
    ├── utils/
    ├── components/
    ├── pages/
    └── tests/
```

## Chạy Local Dev

Yêu cầu Backend FastAPI đang chạy ở `http://localhost:8000`:

```bash
cd apps/frontend
npm install
npm run dev
```

Mở `http://localhost:5173`. Vite dev server tự động proxy `/api` và `/health` sang `http://localhost:8000`.

## Kiểm thử & Build

```bash
cd apps/frontend
npm run typecheck
npm run test
npm run build
```

## Biến môi trường Runtime (Docker / Kubernetes)

Container Nginx đọc các biến môi trường lúc khởi động và sinh `/usr/share/nginx/html/env.js`:

- `BACKEND_API_URL` (mặc định `http://backend:8000`)
- `SAFETY_CENTER_LAT` (mặc định `10.7725`)
- `SAFETY_CENTER_LON` (mặc định `106.6578`)
- `SAFETY_RADIUS_KM` (mặc định `1.2`)
- `STALE_AFTER_SECONDS` (mặc định `15`)

## API Contract (FastAPI Backend v2.0)

| Chức năng | Endpoint |
|---|---|
| Fleet & Live Trails | `GET /api/uavs?include_paths=true` |
| Đường bay đơn chiếc | `GET /api/uavs/{uav_id}/path` |
| Lịch sử TimescaleDB | `GET /api/uavs/{uav_id}/history` |
| Lệnh đơn chiếc | `POST /api/uavs/{uav_id}/command` |
| Lệnh bầy đàn | `POST /api/swarm/commands` |
| Lưu nhật ký MinIO | `POST /api/logs/archive/{uav_id}` |
| Danh sách & nội dung log | `GET /api/logs`, `GET /api/logs/{filename}` |
