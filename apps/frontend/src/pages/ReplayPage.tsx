import type { GeoJsonFeatureCollection } from "../hooks/useNoFlyZones";
import type { MonitorSettings, UAVRecord } from "../types/uav";
import { FlightReplayPlayer } from "../components/replay/FlightReplayPlayer";

interface ReplayPageProps {
  uavs: UAVRecord[];
  settings: MonitorSettings;
  noFlyZones: GeoJsonFeatureCollection | null;
}

export function ReplayPage({ uavs, settings, noFlyZones }: ReplayPageProps) {
  return <FlightReplayPlayer uavs={uavs} settings={settings} noFlyZones={noFlyZones} />;
}
