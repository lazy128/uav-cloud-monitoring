export type UAVStatus = "NORMAL" | "WARNING_OFF_TRACK" | "STALE" | "UNKNOWN";

export interface UAVRecord {
  uav_id: string;
  lat: number;
  lon: number;
  alt: number | null;
  speed: number | null;
  battery: number | null;
  timestamp: number | null;
  distance_km: number | null;
  flight_mode: string;
  ack_status: string | null;
  last_command: string | null;
  last_command_id: string | null;
  raw_status: string;
  status: UAVStatus;
  fresh: boolean;
  age: number | null;
}

export interface TrackPoint {
  uav_id?: string;
  lat: number;
  lon: number;
  alt?: number | null;
  speed?: number | null;
  battery?: number | null;
  timestamp?: number | null;
  distance_km?: number | null;
  status?: string;
}

export interface FleetStats {
  total: number;
  normal: number;
  warning: number;
  stale: number;
}

export type SingleCommandType = "RTH" | "HOVER" | "RESUME" | "LAND";

export interface SingleCommandResponse {
  status: string;
  command_id: string;
  uav_id: string;
  command: SingleCommandType;
}

export interface SwarmCommandPayload {
  command: "SWARM_RTH" | "FORMATION_SYNC";
  formation?: "CIRCLE" | "V_SHAPE";
  radius_km?: number;
  angular_speed?: number;
  base_alt?: number;
  lead_time_sec?: number;
}

export interface SwarmCommandResponse {
  status: string;
  command_id: string;
  command: string;
  formation: string;
  execute_at: number;
  uav_count: number;
  assignments: Record<string, unknown>;
}

export interface ArchiveLogItem {
  filename: string;
  size_bytes: number | null;
  last_modified: string | null;
}

export interface ArchiveLogContent {
  uav_id?: string;
  archived_at?: string;
  source?: string;
  points_count?: number;
  total_points?: number;
  points: TrackPoint[];
}

export interface ArchiveResult {
  message: string;
  filename: string;
  points_count: number;
  source: string;
}

export interface HistoryResponse {
  uav_id: string;
  source: string;
  points_count: number;
  points: TrackPoint[];
}

export type NavPage = "monitor" | "replay" | "logs";

export interface MonitorSettings {
  autoRefresh: boolean;
  refreshIntervalSec: 2 | 3 | 5 | 10;
  basemap: "dark" | "osm";
  showTrails: boolean;
  showSafeZone: boolean;
  warningAudio: boolean;
}
