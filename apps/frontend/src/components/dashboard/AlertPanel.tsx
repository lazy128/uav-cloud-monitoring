import { AlertTriangle, CheckCircle2, WifiOff } from "lucide-react";
import type { UAVRecord } from "../../types/uav";
import { formatIctTime, formatNum } from "../../utils/format";

interface AlertPanelProps {
  uavs: UAVRecord[];
  error: string | null;
  onSelectUav?: (id: string) => void;
}

export function AlertPanel({ uavs, error, onSelectUav }: AlertPanelProps) {
  const warnings = uavs.filter((u) => u.status === "WARNING_OFF_TRACK");
  const stale = uavs.filter((u) => !u.fresh);
  const hasFresh = uavs.some((u) => u.fresh);

  return (
    <div className="rounded-xl border border-[#223d5b] bg-[#11243a]/90 p-4">
      <div className="mb-3 flex items-center justify-between">
        <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-[#e8f3ff]">
          <AlertTriangle className="h-4 w-4 text-[#fa5364]" />
          Cảnh báo ({warnings.length})
        </div>
        {stale.length > 0 && (
          <span className="rounded-full bg-[#efb32a]/15 px-2 py-0.5 text-[10px] font-semibold text-[#efb32a]">
            {stale.length} mất cập nhật
          </span>
        )}
      </div>

      {error ? (
        <div className="flex items-center gap-2 rounded-lg border border-[#fa5364]/40 bg-[#fa5364]/15 p-3 text-xs text-[#fa5364]">
          <WifiOff className="h-4 w-4 shrink-0" />
          <span>Mất kết nối Backend: không thể xác định trạng thái an toàn.</span>
        </div>
      ) : !hasFresh ? (
        <div className="rounded-lg border border-[#efb32a]/40 bg-[#efb32a]/10 p-3 text-xs text-[#efb32a]">
          Chưa có telemetry mới hợp lệ.
        </div>
      ) : warnings.length === 0 ? (
        <div className="flex items-center gap-2 rounded-lg border border-[#22dd94]/30 bg-[#22dd94]/10 p-3 text-xs text-[#22dd94]">
          <CheckCircle2 className="h-4 w-4 shrink-0" />
          <span>Không có UAV lệch hành lang.</span>
        </div>
      ) : (
        <div className="max-h-48 space-y-2 overflow-y-auto pr-1">
          {warnings.map((u) => (
            <button
              key={u.uav_id}
              type="button"
              onClick={() => onSelectUav?.(u.uav_id)}
              className="flex w-full items-center justify-between rounded-lg border border-[#fa5364]/35 bg-[#fa5364]/10 px-3 py-2 text-left text-xs hover:bg-[#fa5364]/20"
            >
              <div>
                <div className="font-bold text-[#fa5364]">{u.uav_id} · Vượt hành lang</div>
                <div className="text-[11px] text-[#e8f3ff]/80">
                  Cách tâm {formatNum(u.distance_km, "km", 3)} · {formatIctTime(u.timestamp)}
                </div>
              </div>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
