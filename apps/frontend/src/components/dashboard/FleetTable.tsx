import { useMemo, useState } from "react";
import { Search } from "lucide-react";
import type { UAVRecord, UAVStatus } from "../../types/uav";
import { formatNum } from "../../utils/format";
import { StatusBadge } from "../common/StatusBadge";

interface FleetTableProps {
  uavs: UAVRecord[];
  selectedId: string;
  onSelectUav: (id: string) => void;
}

type FilterType = "ALL" | UAVStatus;

export function FleetTable({ uavs, selectedId, onSelectUav }: FleetTableProps) {
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState<FilterType>("ALL");

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return uavs.filter((u) => {
      if (filter !== "ALL" && u.status !== filter) return false;
      if (q && !u.uav_id.toLowerCase().includes(q)) return false;
      return true;
    });
  }, [uavs, query, filter]);

  return (
    <div className="rounded-xl border border-[#223d5b] bg-[#11243a]/90 p-4">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div className="text-xs font-bold uppercase tracking-wider text-[#e8f3ff]">
          Danh sách UAV ({filtered.length}/{uavs.length})
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="relative">
            <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[#97b1cc]" />
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Tìm UAV..."
              className="w-36 rounded-lg border border-[#223d5b] bg-[#081421] py-1 pl-8 pr-2.5 text-xs text-[#e8f3ff] placeholder:text-[#758fab]"
            />
          </div>

          <select
            value={filter}
            onChange={(e) => setFilter(e.target.value as FilterType)}
            className="rounded-lg border border-[#223d5b] bg-[#081421] px-2.5 py-1 text-xs text-[#e8f3ff]"
          >
            <option value="ALL">Tất cả</option>
            <option value="NORMAL">An toàn</option>
            <option value="WARNING_OFF_TRACK">Cảnh báo</option>
            <option value="STALE">Mất cập nhật</option>
          </select>
        </div>
      </div>

      {filtered.length === 0 ? (
        <div className="rounded-lg bg-[#081421]/60 p-4 text-center text-xs text-[#97b1cc]">
          Không có UAV phù hợp.
        </div>
      ) : (
        <div className="max-h-72 overflow-y-auto overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="sticky top-0 bg-[#11243a]">
              <tr className="border-b border-[#223d5b] text-[10px] uppercase tracking-wider text-[#97b1cc]">
                <th className="py-2 pr-3">UAV</th>
                <th className="py-2 pr-3">Trạng thái</th>
                <th className="py-2 pr-3">Chế độ / ACK</th>
                <th className="py-2 pr-3 text-right">Độ cao</th>
                <th className="py-2 text-right">Pin</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#192a42]">
              {filtered.map((u) => {
                const isSel = u.uav_id === selectedId;
                return (
                  <tr
                    key={u.uav_id}
                    onClick={() => onSelectUav(u.uav_id)}
                    className={`cursor-pointer transition ${
                      isSel ? "bg-[#1687ff]/15" : "hover:bg-[#17304d]/60"
                    }`}
                  >
                    <td className="py-2 pr-3 font-bold text-[#e8f3ff]">{u.uav_id}</td>
                    <td className="py-2 pr-3">
                      <StatusBadge status={u.status} />
                    </td>
                    <td className="py-2 pr-3 text-[#b6cbe7]">
                      {u.flight_mode}
                      {u.ack_status ? ` · ${u.ack_status}` : ""}
                    </td>
                    <td className="py-2 pr-3 text-right text-[#e8f3ff]">{formatNum(u.alt, "m")}</td>
                    <td className="py-2 text-right text-[#e8f3ff]">{formatNum(u.battery, "%")}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
