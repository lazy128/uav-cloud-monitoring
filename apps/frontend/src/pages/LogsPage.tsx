import type { UAVRecord } from "../types/uav";
import { FlightLogsManager } from "../components/logs/FlightLogsManager";

export function LogsPage({ uavs }: { uavs: UAVRecord[] }) {
  return <FlightLogsManager uavs={uavs} />;
}
