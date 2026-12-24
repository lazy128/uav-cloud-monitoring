import { Radio } from "lucide-react";
import type { UAVRecord } from "../../types/uav";
import { formatIctTime, formatNum } from "../../utils/format";
import { StatusBadge } from "../common/StatusBadge";

interface TelemetryHudProps {
  uavs: UAVRecord[];
  selectedId: string;
  onSelectUav: (id: string) => void;
  embedded?: boolean;
}

export function TelemetryHud({ uavs, selectedId, onSelectUav, embedded = false }: TelemetryHudProps) {
  const active = uavs.find((u) => u.uav_id === selectedId) ?? uavs[0] ?? null;

  const content = (
    <>
      <div className="mb-3 flex items-center justify-between gap-2">
        {!embedded ? (
          <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-[#e8f3ff]">
            <Radio className="h-4 w-4 text-[#1687ff]" />
            Thông số UAV
          </div>
        ) : (
          <span className="text-xs font-semibold text-[#97b1cc]">Thiết bị</span>
        )}
        <div className="flex items-center gap-2">
          {active && <StatusBadge status={active.status} />}
          <select
            value={active?.uav_id ?? ""}
            onChange={(e) => onSelectUav(e.target.value)}
            disabled={uavs.length === 0}
            className="rounded-lg border border-[#223d5b] bg-[#081421] px-2.5 py-1 text-xs text-[#e8f3ff] disabled:opacity-50"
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
        </div>
      </div>

      {!active ? (
        <div className="rounded-lg border border-dashed border-[#223d5b] bg-[#081421]/60 p-4 text-center text-xs text-[#97b1cc]">
          Chưa có dữ liệu telemetry.
        </div>
      ) : (
        <dl className="divide-y divide-[#192a42] text-xs">
          <HudRow label="Độ cao" value={formatNum(active.alt, "m")} />
          <HudRow label="Vận tốc" value={formatNum(active.speed, "km/h")} />
          <HudRow label="Pin" value={formatNum(active.battery, "%")} />
          <HudRow label="Cách tâm" value={formatNum(active.distance_km, "km", 3)} />
          <HudRow label="Chế độ bay" value={active.flight_mode} />
          <HudRow
            label="ACK lệnh"
            value={active.ack_status ? `${active.last_command ?? "—"} · ${active.ack_status}` : "—"}
          />
          <HudRow label="Tọa độ" value={`${active.lat.toFixed(5)}, ${active.lon.toFixed(5)}`} />
          <HudRow label="Cập nhật" value={formatIctTime(active.timestamp)} />
        </dl>
      )}
    </>
  );

  if (embedded) return content;

  return (
    <div className="rounded-xl border border-[#223d5b] bg-[#11243a]/90 p-4">
      {content}
    </div>
  );
}

function HudRow({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-center justify-between py-1.5">
      <dt className="text-[#97b1cc]">{label}</dt>
      <dd className="font-semibold tabular-nums text-[#e8f3ff]">{value}</dd>
    </div>
  );
}
