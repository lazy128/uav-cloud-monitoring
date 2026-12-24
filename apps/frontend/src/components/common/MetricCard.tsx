import type { ReactNode } from "react";

interface MetricCardProps {
  label: string;
  value: string;
  note?: string;
  icon: ReactNode;
  variant?: "default" | "green" | "red" | "amber";
}

const VARIANT_CLASSES: Record<NonNullable<MetricCardProps["variant"]>, string> = {
  default: "border-[#223d5b] text-[#1687ff]",
  green: "border-[#22dd94]/30 text-[#22dd94]",
  red: "border-[#fa5364]/40 text-[#fa5364]",
  amber: "border-[#efb32a]/35 text-[#efb32a]",
};

export function MetricCard({ label, value, note, icon, variant = "default" }: MetricCardProps) {
  const accent = VARIANT_CLASSES[variant];
  return (
    <div className={`flex items-center gap-3 rounded-xl border bg-[#11243a]/90 px-4 py-3 ${accent.split(" ")[0]}`}>
      <div className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-[#081421] ${accent.split(" ")[1]}`}>
        {icon}
      </div>
      <div className="min-w-0">
        <div className="text-[11px] font-medium uppercase tracking-wider text-[#97b1cc]">{label}</div>
        <div className="text-xl font-bold leading-tight tabular-nums text-[#e8f3ff]">{value}</div>
        {note && <div className="truncate text-[11px] text-[#97b1cc]">{note}</div>}
      </div>
    </div>
  );
}
