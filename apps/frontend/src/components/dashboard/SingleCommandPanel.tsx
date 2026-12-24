import { useState } from "react";
import { ArrowDownToLine, Home, Pause, Play, Send } from "lucide-react";
import { sendSingleCommand } from "../../api/client";
import type { SingleCommandType, UAVRecord } from "../../types/uav";

interface SingleCommandPanelProps {
  uavs: UAVRecord[];
  selectedId: string;
  onSelectUav: (id: string) => void;
  error: string | null;
  onCommandSent?: () => void;
  embedded?: boolean;
}

export function SingleCommandPanel({
  uavs,
  selectedId,
  onSelectUav,
  error,
  onCommandSent,
  embedded = false,
}: SingleCommandPanelProps) {
  const [confirmed, setConfirmed] = useState(false);
  const [sending, setSending] = useState(false);
  const [feedback, setFeedback] = useState<{ kind: "ok" | "err"; text: string } | null>(null);

  const target = uavs.find((u) => u.uav_id === selectedId) ?? uavs[0] ?? null;
  const allowed = Boolean(target && target.fresh && !error && confirmed && !sending);

  async function dispatch(cmd: SingleCommandType) {
    if (!target) return;
    setSending(true);
    setFeedback(null);
    try {
      const res = await sendSingleCommand(target.uav_id, cmd);
      setFeedback({
        kind: "ok",
        text: `Đã gửi ${res.command} -> ${res.uav_id} (${res.command_id})`,
      });
      onCommandSent?.();
    } catch (err) {
      setFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : "Gửi lệnh thất bại",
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
            <Send className="h-4 w-4 text-[#1687ff]" />
            Điều khiển đơn chiếc
          </div>
        ) : (
          <span className="text-xs font-semibold text-[#97b1cc]">Thiết bị nhận lệnh</span>
        )}
        <select
          value={target?.uav_id ?? ""}
          onChange={(e) => {
            onSelectUav(e.target.value);
            setConfirmed(false);
            setFeedback(null);
          }}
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

      {target && !target.fresh && (
        <div className="rounded-lg border border-[#efb32a]/40 bg-[#efb32a]/10 px-2.5 py-1.5 text-[11px] text-[#efb32a]">
          Telemetry quá hạn; lệnh bị khóa.
        </div>
      )}

      <label className="flex cursor-pointer items-center gap-2 text-xs text-[#b6cbe7]">
        <input
          type="checkbox"
          checked={confirmed}
          onChange={(e) => setConfirmed(e.target.checked)}
          className="accent-[#1687ff]"
        />
        <span>Xác nhận gửi lệnh cho {target?.uav_id ?? "UAV"}</span>
      </label>

      <div className="grid grid-cols-2 gap-2">
        <button
          type="button"
          disabled={!allowed}
          onClick={() => void dispatch("RTH")}
          className="flex items-center justify-center gap-1.5 rounded-lg bg-[#1687ff] px-3 py-2 text-xs font-semibold text-white hover:bg-[#147af3] disabled:cursor-not-allowed disabled:opacity-40"
        >
          <Home className="h-3.5 w-3.5" />
          RTH
        </button>
        <button
          type="button"
          disabled={!allowed}
          onClick={() => void dispatch("HOVER")}
          className="flex items-center justify-center gap-1.5 rounded-lg border border-[#223d5b] bg-[#081421] px-3 py-2 text-xs font-semibold text-[#e8f3ff] hover:border-[#1687ff] disabled:cursor-not-allowed disabled:opacity-40"
        >
          <Pause className="h-3.5 w-3.5" />
          HOVER
        </button>
        <button
          type="button"
          disabled={!allowed}
          onClick={() => void dispatch("RESUME")}
          className="flex items-center justify-center gap-1.5 rounded-lg border border-[#223d5b] bg-[#081421] px-3 py-2 text-xs font-semibold text-[#e8f3ff] hover:border-[#1687ff] disabled:cursor-not-allowed disabled:opacity-40"
        >
          <Play className="h-3.5 w-3.5" />
          RESUME
        </button>
        <button
          type="button"
          disabled={!allowed}
          onClick={() => void dispatch("LAND")}
          className="flex items-center justify-center gap-1.5 rounded-lg border border-[#fa5364]/40 bg-[#fa5364]/15 px-3 py-2 text-xs font-semibold text-[#fa5364] hover:bg-[#fa5364]/25 disabled:cursor-not-allowed disabled:opacity-40"
        >
          <ArrowDownToLine className="h-3.5 w-3.5" />
          LAND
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
