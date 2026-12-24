import { useState } from "react";
import { Layers, RotateCcw } from "lucide-react";
import { sendSwarmCommand } from "../../api/client";
import type { SwarmCommandPayload, UAVRecord } from "../../types/uav";

interface SwarmCommandPanelProps {
  uavs: UAVRecord[];
  error: string | null;
  onCommandSent?: () => void;
  embedded?: boolean;
}

export function SwarmCommandPanel({ uavs, error, onCommandSent, embedded = false }: SwarmCommandPanelProps) {
  const [formation, setFormation] = useState<"CIRCLE" | "V_SHAPE">("CIRCLE");
  const [radiusKm, setRadiusKm] = useState(0.5);
  const [baseAlt, setBaseAlt] = useState(60);
  const [confirmed, setConfirmed] = useState(false);
  const [sending, setSending] = useState(false);
  const [feedback, setFeedback] = useState<{ kind: "ok" | "err"; text: string } | null>(null);

  const freshCount = uavs.filter((u) => u.fresh).length;
  const allowed = Boolean(freshCount > 0 && !error && confirmed && !sending);

  async function dispatch(payload: SwarmCommandPayload) {
    setSending(true);
    setFeedback(null);
    try {
      const res = await sendSwarmCommand(payload);
      setFeedback({
        kind: "ok",
        text: `Đã phát ${res.command} tới ${res.uav_count} UAV (${res.command_id})`,
      });
      onCommandSent?.();
    } catch (err) {
      setFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : "Gửi lệnh bầy đàn thất bại",
      });
    } finally {
      setSending(false);
    }
  }

  const content = (
    <div className="space-y-3">
      <div className="flex items-center justify-between">
        {!embedded ? (
          <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-[#e8f3ff]">
            <Layers className="h-4 w-4 text-[#1687ff]" />
            Điều phối bầy đàn
          </div>
        ) : (
          <span className="text-xs font-semibold text-[#97b1cc]">Đội hình bầy đàn</span>
        )}
        <span className="text-[11px] text-[#97b1cc]">{freshCount} UAV hoạt động</span>
      </div>

      <div className="grid grid-cols-3 gap-2 text-xs">
        <label>
          <span className="mb-1 block text-[10px] uppercase text-[#97b1cc]">Đội hình</span>
          <select
            value={formation}
            onChange={(e) => setFormation(e.target.value as "CIRCLE" | "V_SHAPE")}
            className="w-full rounded-lg border border-[#223d5b] bg-[#081421] px-2 py-1 text-xs text-[#e8f3ff]"
          >
            <option value="CIRCLE">CIRCLE</option>
            <option value="V_SHAPE">V_SHAPE</option>
          </select>
        </label>

        <label>
          <span className="mb-1 block text-[10px] uppercase text-[#97b1cc]">Bán kính (km)</span>
          <input
            type="number"
            min={0.1}
            max={5}
            step={0.1}
            value={radiusKm}
            onChange={(e) => setRadiusKm(Number(e.target.value))}
            className="w-full rounded-lg border border-[#223d5b] bg-[#081421] px-2 py-1 text-xs text-[#e8f3ff]"
          />
        </label>

        <label>
          <span className="mb-1 block text-[10px] uppercase text-[#97b1cc]">Độ cao (m)</span>
          <input
            type="number"
            min={10}
            max={500}
            step={5}
            value={baseAlt}
            onChange={(e) => setBaseAlt(Number(e.target.value))}
            className="w-full rounded-lg border border-[#223d5b] bg-[#081421] px-2 py-1 text-xs text-[#e8f3ff]"
          />
        </label>
      </div>

      <label className="flex cursor-pointer items-center gap-2 text-xs text-[#b6cbe7]">
        <input
          type="checkbox"
          checked={confirmed}
          onChange={(e) => setConfirmed(e.target.checked)}
          className="accent-[#1687ff]"
        />
        <span>Xác nhận phát lệnh đồng bộ bầy đàn</span>
      </label>

      <div className="grid grid-cols-2 gap-2">
        <button
          type="button"
          disabled={!allowed}
          onClick={() => void dispatch({ command: "SWARM_RTH", base_alt: baseAlt })}
          className="flex items-center justify-center gap-1.5 rounded-lg bg-[#1687ff] px-3 py-2 text-xs font-semibold text-white hover:bg-[#147af3] disabled:cursor-not-allowed disabled:opacity-40"
        >
          <RotateCcw className="h-3.5 w-3.5" />
          SWARM RTH
        </button>
        <button
          type="button"
          disabled={!allowed}
          onClick={() =>
            void dispatch({
              command: "FORMATION_SYNC",
              formation,
              radius_km: radiusKm,
              base_alt: baseAlt,
            })
          }
          className="flex items-center justify-center gap-1.5 rounded-lg border border-[#223d5b] bg-[#081421] px-3 py-2 text-xs font-semibold text-[#e8f3ff] hover:border-[#1687ff] disabled:cursor-not-allowed disabled:opacity-40"
        >
          <Layers className="h-3.5 w-3.5" />
          ĐỒNG BỘ
        </button>
      </div>

      {feedback && (
        <div
          className={`rounded-lg px-2.5 py-1.5 text-[11px] ${
            feedback.kind === "ok"
              ? "border border-[#22dd94]/35 bg-[#22dd94]/10 text-[#22dd94]"
              : "border border-[#fa5364]/35 bg-[#fa5364]/10 text-[#fa5364]"
          }`}
        >
          {feedback.text}
        </div>
      )}
    </div>
  );

  if (embedded) return content;

  return (
    <div className="rounded-xl border border-[#223d5b] bg-[#11243a]/90 p-4">
      {content}
    </div>
  );
}
