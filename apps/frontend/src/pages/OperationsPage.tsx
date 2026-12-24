import { AlertTriangle, CheckCircle2, Compass, Radio } from "lucide-react";
import { getRuntimeConfig } from "../config";
import type { GeoJsonFeatureCollection } from "../hooks/useNoFlyZones";
import type { MonitorSettings, TrackPoint, UAVRecord } from "../types/uav";
import { computeFleetStats } from "../utils/normalize";
import { MetricCard } from "../components/common/MetricCard";
import { AlertPanel } from "../components/dashboard/AlertPanel";
import { FleetTable } from "../components/dashboard/FleetTable";
import { UavInspectorPanel } from "../components/dashboard/UavInspectorPanel";
import { MapLegend } from "../components/map/MapLegend";
import { TacticalMap } from "../components/map/TacticalMap";

interface OperationsPageProps {
  uavs: UAVRecord[];
  tracks: Record<string, TrackPoint[]>;
  error: string | null;
  selectedId: string;
  onSelectUav: (id: string) => void;
  settings: MonitorSettings;
  noFlyZones: GeoJsonFeatureCollection | null;
  onRefresh: () => void;
}

export function OperationsPage({
  uavs,
  tracks,
  error,
  selectedId,
  onSelectUav,
  settings,
  noFlyZones,
  onRefresh,
}: OperationsPageProps) {
  const stats = computeFleetStats(uavs);
  const cfg = getRuntimeConfig();

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <MetricCard
          label="Tổng UAV"
          value={String(stats.total).padStart(2, "0")}
          icon={<Radio className="h-5 w-5" />}
        />
        <MetricCard
          label="An toàn"
          value={String(stats.normal).padStart(2, "0")}
          icon={<CheckCircle2 className="h-5 w-5" />}
          variant="green"
        />
        <MetricCard
          label="Cảnh báo"
          value={String(stats.warning).padStart(2, "0")}
          icon={<AlertTriangle className="h-5 w-5" />}
          variant="red"
        />
        <MetricCard
          label="Vùng giám sát"
          value={`${cfg.safetyRadiusKm} km`}
          note={stats.stale > 0 ? `${stats.stale} mất cập nhật` : undefined}
          icon={<Compass className="h-5 w-5" />}
          variant="amber"
        />
      </div>

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-12">
        <div className="xl:col-span-8 space-y-4">
          <div className="rounded-xl border border-[#223d5b] bg-[#11243a]/90 p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-xs font-bold uppercase tracking-wider text-[#e8f3ff]">
                Bản đồ thời gian thực
              </span>
              <MapLegend />
            </div>
            <TacticalMap
              uavs={uavs}
              tracks={settings.showTrails ? tracks : {}}
              selectedId={selectedId}
              onSelectUav={onSelectUav}
              basemap={settings.basemap}
              showSafeZone={settings.showSafeZone}
              noFlyZones={noFlyZones}
              heightClass="h-[460px]"
            />
          </div>

          <FleetTable uavs={uavs} selectedId={selectedId} onSelectUav={onSelectUav} />
        </div>

        <div className="xl:col-span-4 space-y-4">
          <UavInspectorPanel
            uavs={uavs}
            selectedId={selectedId}
            onSelectUav={onSelectUav}
            error={error}
            onCommandSent={onRefresh}
          />
          <AlertPanel uavs={uavs} error={error} onSelectUav={onSelectUav} />
        </div>
      </div>
    </div>
  );
}
