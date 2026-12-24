import type { UAVStatus } from "../../types/uav";
import { statusLabel } from "../../utils/format";

const STYLES: Record<UAVStatus, string> = {
  NORMAL: "bg-[#22dd94]/15 text-[#22dd94] border-[#22dd94]/35",
  WARNING_OFF_TRACK: "bg-[#fa5364]/15 text-[#fa5364] border-[#fa5364]/40",
  STALE: "bg-[#efb32a]/15 text-[#efb32a] border-[#efb32a]/40",
  UNKNOWN: "bg-slate-500/15 text-slate-300 border-slate-500/35",
};

export function StatusBadge({ status }: { status: UAVStatus }) {
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-[11px] font-semibold ${STYLES[status]}`}>
      <span className="h-1.5 w-1.5 rounded-full bg-current" />
      {statusLabel(status)}
    </span>
  );
}
