import { useEffect, useState } from "react";
import { Pause, Play, RotateCcw } from "lucide-react";
import { fetchLogContent, fetchLogs, fetchUavHistory } from "../../api/client";
import type { GeoJsonFeatureCollection } from "../../hooks/useNoFlyZones";
import type { MonitorSettings, TrackPoint, UAVRecord } from "../../types/uav";
import { formatIctTime, formatNum } from "../../utils/format";
import { normalizePoints } from "../../utils/normalize";
import { TacticalMap } from "../map/TacticalMap";

interface FlightReplayPlayerProps {
  uavs: UAVRecord[];
  settings: MonitorSettings;
  noFlyZones: GeoJsonFeatureCollection | null;
}

type ReplaySource = "minio" | "timescaledb";

export function FlightReplayPlayer({ uavs, settings, noFlyZones }: FlightReplayPlayerProps) {
  const [source, setSource] = useState<ReplaySource>("timescaledb");
  const [logNames, setLogNames] = useState<string[]>([]);
  const [selectedLog, setSelectedLog] = useState("");
  const [selectedUav, setSelectedUav] = useState("");
  const [points, setPoints] = useState<TrackPoint[]>([]);
  const [cursor, setCursor] = useState(0);
  const [running, setRunning] = useState(false);
  const [speed, setSpeed] = useState<1 | 2 | 5 | 10>(2);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetchLogs()
      .then((res) => {
        const names = (res.logs ?? []).map((l) => l.filename).filter(Boolean);
        setLogNames(names);
        if (names.length > 0 && !selectedLog) {
          setSelectedLog(names[0]);
        }
      })
      .catch((err) => {
        if (source === "minio") {
          setError(err instanceof Error ? err.message : "Không tải được danh sách MinIO");
        }
      });
  }, []);

  useEffect(() => {
    if (!selectedUav && uavs.length > 0) {
      setSelectedUav(uavs[0].uav_id);
    }
  }, [uavs, selectedUav]);

  useEffect(() => {
    if (source === "minio" && !selectedLog) return;
    if (source === "timescaledb" && !selectedUav) return;

    let active = true;
    setLoading(true);
    setError(null);
    setRunning(false);
    setCursor(0);

    const load =
      source === "minio"
        ? fetchLogContent(selectedLog).then((data) => normalizePoints(data))
        : fetchUavHistory(selectedUav, { max_points: 1000 }).then((data) => normalizePoints(data));

    load
      .then((pts) => {
        if (!active) return;
        setPoints(pts);
      })
      .catch((err) => {
        if (!active) return;
        setPoints([]);
        setError(err instanceof Error ? err.message : "Không tải được dữ liệu hành trình");
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [source, selectedLog, selectedUav]);

  useEffect(() => {
    if (!running || points.length <= 1) return;
    const id = setInterval(() => {
      setCursor((prev) => {
        const next = prev + speed;
        if (next >= points.length - 1) {
          setRunning(false);
          return points.length - 1;
        }
        return next;
      });
    }, 500);
    return () => clearInterval(id);
  }, [running, speed, points.length]);

  const maxPos = Math.max(0, points.length - 1);
  const safeCursor = Math.min(cursor, maxPos);
  const activePoint = points[safeCursor] ?? null;
  const traveled = points.slice(0, safeCursor + 1);

  return (
    <div className="space-y-4">
      <div className="space-y-3 rounded-xl border border-[#223d5b] bg-[#11243a]/90 p-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <div className="inline-flex rounded-lg border border-[#223d5b] bg-[#081421] p-0.5 text-xs">
              <button
                type="button"
                onClick={() => setSource("timescaledb")}
                className={`rounded-md px-3 py-1 font-medium transition ${
                  source === "timescaledb" ? "bg-[#1687ff] text-white" : "text-[#97b1cc] hover:text-white"
                }`}
              >
                TimescaleDB
              </button>
              <button
                type="button"
                onClick={() => setSource("minio")}
                className={`rounded-md px-3 py-1 font-medium transition ${
                  source === "minio" ? "bg-[#1687ff] text-white" : "text-[#97b1cc] hover:text-white"
                }`}
              >
                MinIO
              </button>
            </div>

            {source === "minio" ? (
              <select
                value={selectedLog}
                onChange={(e) => setSelectedLog(e.target.value)}
                disabled={logNames.length === 0}
                className="rounded-lg border border-[#223d5b] bg-[#081421] px-2.5 py-1.5 text-xs text-[#e8f3ff] disabled:opacity-50"
              >
                {logNames.length === 0 ? (
                  <option value="">Chưa có tệp nhật ký</option>
                ) : (
                  logNames.map((n) => (
                    <option key={n} value={n}>
                      {n}
                    </option>
                  ))
                )}
              </select>
            ) : (
              <select
                value={selectedUav}
                onChange={(e) => setSelectedUav(e.target.value)}
                disabled={uavs.length === 0}
                className="rounded-lg border border-[#223d5b] bg-[#081421] px-2.5 py-1.5 text-xs text-[#e8f3ff] disabled:opacity-50"
              >
                {uavs.length === 0 ? (
                  <option value="">Không có UAV</option>
                ) : (
                  uavs.map((u) => (
                    <option key={u.uav_id} value={u.uav_id}>
                      {u.uav_id}
                    </option>
                  ))
                )}
              </select>
            )}
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={maxPos === 0 || loading}
              onClick={() => {
                if (!running && safeCursor >= maxPos) setCursor(0);
                setRunning((v) => !v);
              }}
              className="inline-flex items-center gap-1.5 rounded-lg bg-[#1687ff] px-3 py-1.5 text-xs font-semibold text-white hover:bg-[#147af3] disabled:opacity-40"
            >
              {running ? <Pause className="h-3.5 w-3.5" /> : <Play className="h-3.5 w-3.5" />}
              {running ? "Tạm dừng" : "Phát"}
            </button>

            <button
              type="button"
              disabled={points.length === 0}
              onClick={() => {
                setRunning(false);
                setCursor(0);
              }}
              className="inline-flex items-center gap-1.5 rounded-lg border border-[#223d5b] bg-[#081421] px-3 py-1.5 text-xs font-medium text-[#e8f3ff] hover:border-[#1687ff] disabled:opacity-40"
            >
              <RotateCcw className="h-3.5 w-3.5" />
              Từ đầu
            </button>

            <select
              value={speed}
              onChange={(e) => setSpeed(Number(e.target.value) as 1 | 2 | 5 | 10)}
              className="rounded-lg border border-[#223d5b] bg-[#081421] px-2 py-1.5 text-xs text-[#e8f3ff]"
            >
              <option value={1}>1x</option>
              <option value={2}>2x</option>
              <option value={5}>5x</option>
              <option value={10}>10x</option>
            </select>
          </div>
        </div>

        {maxPos > 0 && (
          <div className="flex items-center gap-3 border-t border-[#192a42] pt-2.5 text-xs text-[#97b1cc]">
            <span className="shrink-0 tabular-nums">
              {safeCursor + 1} / {points.length}
            </span>
            <input
              type="range"
              min={0}
              max={maxPos}
              value={safeCursor}
              onChange={(e) => {
                setRunning(false);
                setCursor(Number(e.target.value));
              }}
              className="w-full accent-[#1687ff]"
            />
          </div>
        )}
      </div>

      {error && (
        <div className="rounded-xl border border-[#fa5364]/40 bg-[#fa5364]/15 px-4 py-2.5 text-xs text-[#fa5364]">
          {error}
        </div>
      )}

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <div className="lg:col-span-2">
          <TacticalMap
            uavs={[]}
            tracks={{}}
            basemap={settings.basemap}
            showSafeZone={settings.showSafeZone}
            noFlyZones={noFlyZones}
            replayTrack={traveled}
            replayPoint={activePoint}
            heightClass="h-[460px]"
          />
        </div>

        <div className="rounded-xl border border-[#223d5b] bg-[#11243a]/90 p-4 space-y-2.5 text-xs">
          <div className="text-xs font-bold uppercase tracking-wider text-[#e8f3ff]">
            Telemetry tại mốc
          </div>
          {!activePoint ? (
            <div className="rounded-lg bg-[#081421]/60 p-4 text-center text-[#97b1cc]">
              {loading ? "Đang tải dữ liệu..." : "Chưa có điểm dữ liệu."}
            </div>
          ) : (
            <div className="grid grid-cols-2 gap-2">
              <Cell label="Mốc" value={`${safeCursor + 1}/${points.length}`} />
              <Cell label="Độ cao" value={formatNum(activePoint.alt, "m")} />
              <Cell label="Vận tốc" value={formatNum(activePoint.speed, "km/h")} />
              <Cell label="Pin" value={formatNum(activePoint.battery, "%")} />
              <Cell
                label="Tọa độ"
                value={`${activePoint.lat.toFixed(5)}, ${activePoint.lon.toFixed(5)}`}
                span2
              />
              <Cell label="Thời điểm" value={formatIctTime(activePoint.timestamp)} span2 />
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

function Cell({ label, value, span2 = false }: { label: string; value: string; span2?: boolean }) {
  return (
    <div className={`rounded-lg bg-[#081421]/60 px-2.5 py-2 ${span2 ? "col-span-2" : ""}`}>
      <div className="text-[10px] uppercase text-[#97b1cc]">{label}</div>
      <div className="font-semibold text-[#e8f3ff]">{value}</div>
    </div>
  );
}
