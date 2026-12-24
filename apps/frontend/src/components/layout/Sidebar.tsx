import { useState } from "react";
import {
  Activity,
  ChevronDown,
  ChevronRight,
  Compass,
  FileText,
  History,
  Radio,
  Settings,
} from "lucide-react";
import { getRuntimeConfig } from "../../config";
import type { MonitorSettings, NavPage } from "../../types/uav";

interface SidebarProps {
  page: NavPage;
  onNavigate: (page: NavPage) => void;
  settings: MonitorSettings;
  onUpdateSettings: (patch: Partial<MonitorSettings>) => void;
}

const NAV_ITEMS: { id: NavPage; label: string; icon: typeof Activity }[] = [
  { id: "monitor", label: "Giám sát & Điều khiển", icon: Activity },
  { id: "replay", label: "Xem lại hành trình", icon: History },
  { id: "logs", label: "Nhật ký chuyến bay", icon: FileText },
];

export function Sidebar({ page, onNavigate, settings, onUpdateSettings }: SidebarProps) {
  const [openSettings, setOpenSettings] = useState(false);
  const cfg = getRuntimeConfig();

  return (
    <aside className="flex w-52 shrink-0 flex-col border-r border-[#192a42] bg-[#0e1b30] px-2.5 py-3.5">
      <div className="mb-4 flex items-center gap-2.5 border-b border-[#223d5b] pb-4 px-1">
        <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-[#1687ff]/20 text-[#1687ff]">
          <Compass className="h-5 w-5" />
        </div>
        <div>
          <div className="text-sm font-bold tracking-tight text-[#e8f3ff]">UAV Monitoring</div>
          <div className="text-[10px] font-medium uppercase tracking-wider text-[#97b1cc]">Command Center</div>
        </div>
      </div>

      <nav className="flex flex-col gap-1">
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon;
          const active = page === item.id;
          return (
            <button
              key={item.id}
              type="button"
              onClick={() => onNavigate(item.id)}
              className={`flex items-center gap-2.5 rounded-lg px-3 py-2 text-left text-xs font-medium transition ${
                active
                  ? "bg-[#1687ff] text-white shadow-md shadow-[#1687ff]/20"
                  : "text-[#b6cbe7] hover:bg-[#1b3555] hover:text-white"
              }`}
            >
              <Icon className="h-4 w-4 shrink-0" />
              <span>{item.label}</span>
            </button>
          );
        })}
      </nav>

      <div className="mt-4 border-t border-[#192a42] pt-3">
        <button
          type="button"
          onClick={() => setOpenSettings((v) => !v)}
          className="flex w-full items-center justify-between rounded-lg px-2 py-1.5 text-xs font-medium text-[#b6cbe7] hover:bg-[#1b3555]"
        >
          <span className="flex items-center gap-2">
            <Settings className="h-3.5 w-3.5" />
            Cài đặt giám sát
          </span>
          {openSettings ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
        </button>

        {openSettings && (
          <div className="mt-2 space-y-2.5 rounded-lg bg-[#081421]/70 p-2.5 text-xs text-[#b6cbe7]">
            <label className="flex items-center justify-between cursor-pointer">
              <span>Tự cập nhật</span>
              <input
                type="checkbox"
                checked={settings.autoRefresh}
                onChange={(e) => onUpdateSettings({ autoRefresh: e.target.checked })}
                className="accent-[#1687ff]"
              />
            </label>

            <label className="flex items-center justify-between">
              <span>Chu kỳ</span>
              <select
                value={settings.refreshIntervalSec}
                onChange={(e) =>
                  onUpdateSettings({ refreshIntervalSec: Number(e.target.value) as MonitorSettings["refreshIntervalSec"] })
                }
                className="rounded border border-[#223d5b] bg-[#11243a] px-1.5 py-0.5 text-xs text-[#e8f3ff]"
              >
                <option value={2}>2s</option>
                <option value={3}>3s</option>
                <option value={5}>5s</option>
                <option value={10}>10s</option>
              </select>
            </label>

            <label className="flex items-center justify-between">
              <span>Bản đồ</span>
              <select
                value={settings.basemap}
                onChange={(e) => onUpdateSettings({ basemap: e.target.value as "dark" | "osm" })}
                className="rounded border border-[#223d5b] bg-[#11243a] px-1.5 py-0.5 text-xs text-[#e8f3ff]"
              >
                <option value="dark">OSM Dark</option>
                <option value="osm">OSM Light</option>
              </select>
            </label>

            <label className="flex items-center justify-between cursor-pointer">
              <span>Vệt bay</span>
              <input
                type="checkbox"
                checked={settings.showTrails}
                onChange={(e) => onUpdateSettings({ showTrails: e.target.checked })}
                className="accent-[#1687ff]"
              />
            </label>

            <label className="flex items-center justify-between cursor-pointer">
              <span>Hành lang an toàn</span>
              <input
                type="checkbox"
                checked={settings.showSafeZone}
                onChange={(e) => onUpdateSettings({ showSafeZone: e.target.checked })}
                className="accent-[#1687ff]"
              />
            </label>

            <label className="flex items-center justify-between cursor-pointer">
              <span>Âm báo cảnh báo</span>
              <input
                type="checkbox"
                checked={settings.warningAudio}
                onChange={(e) => onUpdateSettings({ warningAudio: e.target.checked })}
                className="accent-[#1687ff]"
              />
            </label>
          </div>
        )}
      </div>

      <div className="mt-auto border-t border-[#192a42] pt-3 px-1 text-[11px] text-[#758fab]">
        <div className="flex items-center gap-1.5 text-[#97b1cc]">
          <Radio className="h-3 w-3 text-[#22dd94]" />
          <span>Nhóm 18 · {cfg.safetyRadiusKm} km</span>
        </div>
      </div>
    </aside>
  );
}
