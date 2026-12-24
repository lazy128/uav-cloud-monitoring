import { RefreshCw } from "lucide-react";

interface HeaderProps {
  title: string;
  error: string | null;
  lastUpdated: number | null;
  onRefresh: () => void;
}

function shortTime(ms: number): string {
  return new Date(ms).toLocaleTimeString("vi-VN", { hour12: false });
}

export function Header({ title, error, lastUpdated, onRefresh }: HeaderProps) {
  return (
    <header className="flex flex-wrap items-center justify-between gap-3 border-b border-[#192a42] bg-[#0b172a]/80 px-5 py-2.5">
      <div className="flex items-center gap-3">
        <h1 className="text-sm font-bold tracking-tight text-[#e8f3ff]">{title}</h1>
        {lastUpdated && (
          <span className="text-[11px] tabular-nums text-[#758fab]">
            {shortTime(lastUpdated)}
          </span>
        )}
      </div>

      <div className="flex items-center gap-2">
        {error ? (
          <span className="inline-flex items-center gap-1.5 rounded-full border border-[#fa5364]/40 bg-[#fa5364]/15 px-2.5 py-0.5 text-[11px] font-semibold text-[#fa5364]">
            <span className="h-1.5 w-1.5 rounded-full bg-current" />
            Mất kết nối
          </span>
        ) : (
          <span className="inline-flex items-center gap-1.5 rounded-full border border-[#22dd94]/35 bg-[#22dd94]/15 px-2.5 py-0.5 text-[11px] font-semibold text-[#22dd94]">
            <span className="h-1.5 w-1.5 rounded-full bg-current" />
            Trực tuyến
          </span>
        )}

        <button
          type="button"
          onClick={onRefresh}
          className="inline-flex items-center gap-1.5 rounded-lg border border-[#223d5b] bg-[#11243a] px-2.5 py-1 text-xs font-medium text-[#e8f3ff] hover:border-[#1687ff] hover:bg-[#17304d]"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          Làm mới
        </button>
      </div>
    </header>
  );
}
