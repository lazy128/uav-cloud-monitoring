import { useState } from "react";
import { Header } from "./components/layout/Header";
import { Sidebar } from "./components/layout/Sidebar";
import { useFleetPolling } from "./hooks/useFleetPolling";
import { useNoFlyZones } from "./hooks/useNoFlyZones";
import { LogsPage } from "./pages/LogsPage";
import { OperationsPage } from "./pages/OperationsPage";
import { ReplayPage } from "./pages/ReplayPage";
import type { MonitorSettings, NavPage } from "./types/uav";

const PAGE_TITLES: Record<NavPage, string> = {
  monitor: "Giám sát & Điều khiển",
  replay: "Xem lại hành trình",
  logs: "Nhật ký chuyến bay",
};

export default function App() {
  const [page, setPage] = useState<NavPage>("monitor");
  const [selectedId, setSelectedId] = useState<string>("");
  const [settings, setSettings] = useState<MonitorSettings>({
    autoRefresh: true,
    refreshIntervalSec: 3,
    basemap: "dark",
    showTrails: true,
    showSafeZone: true,
    warningAudio: false,
  });

  const { uavs, tracks, error, lastUpdated, refreshNow } = useFleetPolling(
    settings.autoRefresh,
    settings.refreshIntervalSec,
    settings.showTrails,
    settings.warningAudio,
  );
  const noFlyZones = useNoFlyZones();

  const updateSettings = (patch: Partial<MonitorSettings>) => {
    setSettings((prev) => ({ ...prev, ...patch }));
  };

  return (
    <div className="flex min-h-screen bg-[#081421] text-[#e8f3ff]">
      <Sidebar
        page={page}
        onNavigate={setPage}
        settings={settings}
        onUpdateSettings={updateSettings}
      />

      <div className="flex min-w-0 flex-1 flex-col">
        <Header
          title={PAGE_TITLES[page]}
          error={error}
          lastUpdated={lastUpdated}
          onRefresh={refreshNow}
        />

        <main className="flex-1 p-4 md:p-5">
          {error && (
            <div className="mb-4 rounded-xl border border-[#fa5364]/40 bg-[#fa5364]/15 px-4 py-2.5 text-xs text-[#fa5364]">
              Backend không khả dụng: {error}
            </div>
          )}

          {page === "monitor" && (
            <OperationsPage
              uavs={uavs}
              tracks={tracks}
              error={error}
              selectedId={selectedId}
              onSelectUav={setSelectedId}
              settings={settings}
              noFlyZones={noFlyZones}
              onRefresh={refreshNow}
            />
          )}

          {page === "replay" && (
            <ReplayPage uavs={uavs} settings={settings} noFlyZones={noFlyZones} />
          )}

          {page === "logs" && <LogsPage uavs={uavs} />}
        </main>
      </div>
    </div>
  );
}
