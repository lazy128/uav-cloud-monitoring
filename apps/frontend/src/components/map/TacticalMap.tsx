import { useEffect, useMemo } from "react";
import L from "leaflet";
import {
  Circle,
  CircleMarker,
  GeoJSON,
  MapContainer,
  Marker,
  Polyline,
  Popup,
  TileLayer,
  Tooltip,
  useMap,
} from "react-leaflet";
import { getRuntimeConfig } from "../../config";
import type { GeoJsonFeatureCollection } from "../../hooks/useNoFlyZones";
import type { TrackPoint, UAVRecord } from "../../types/uav";
import { formatNum, statusLabel } from "../../utils/format";

interface TacticalMapProps {
  uavs: UAVRecord[];
  tracks: Record<string, TrackPoint[]>;
  selectedId?: string;
  onSelectUav?: (uavId: string) => void;
  basemap: "dark" | "osm";
  showSafeZone: boolean;
  noFlyZones?: GeoJsonFeatureCollection | null;
  replayTrack?: TrackPoint[];
  replayPoint?: TrackPoint | null;
  heightClass?: string;
}

function PanController({ target }: { target: [number, number] | null }) {
  const map = useMap();
  useEffect(() => {
    if (target) {
      map.panTo(target, { animate: true, duration: 0.4 });
    }
  }, [map, target]);
  return null;
}

function markerIcon(status: UAVRecord["status"], isSelected: boolean): L.DivIcon {
  const statusClass =
    status === "WARNING_OFF_TRACK"
      ? "danger"
      : status === "STALE"
        ? "stale"
        : status === "UNKNOWN"
          ? "unknown"
          : "";
  const selectedClass = isSelected ? "selected" : "";
  return L.divIcon({
    className: "",
    html: `<div class="uav-marker ${statusClass} ${selectedClass}"></div>`,
    iconSize: [18, 18],
    iconAnchor: [9, 9],
  });
}

export function TacticalMap({
  uavs,
  tracks,
  selectedId,
  onSelectUav,
  basemap,
  showSafeZone,
  noFlyZones,
  replayTrack,
  replayPoint,
  heightClass = "h-[460px]",
}: TacticalMapProps) {
  const cfg = getRuntimeConfig();
  const center: [number, number] = [cfg.safetyCenterLat, cfg.safetyCenterLon];

  const focusTarget = useMemo<[number, number] | null>(() => {
    if (replayPoint) return [replayPoint.lat, replayPoint.lon];
    if (!selectedId) return null;
    const found = uavs.find((u) => u.uav_id === selectedId);
    return found ? [found.lat, found.lon] : null;
  }, [replayPoint, selectedId, uavs]);

  const tileUrl = "https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png";
  const tileAttribution =
    '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>';

  return (
    <div
      className={`w-full overflow-hidden rounded-lg border border-[#223d5b] ${heightClass} ${
        basemap === "dark" ? "map-dark-tiles" : ""
      }`}
    >
      <MapContainer center={center} zoom={14} className="h-full w-full" preferCanvas>
        <TileLayer url={tileUrl} attribution={tileAttribution} />
        <PanController target={focusTarget} />

        {showSafeZone && (
          <Circle
            center={center}
            radius={cfg.safetyRadiusKm * 1000}
            pathOptions={{
              color: "#12c477",
              fillColor: "#40d38f",
              fillOpacity: 0.12,
              weight: 2,
            }}
          >
            <Tooltip>{`Hành lang an toàn (${cfg.safetyRadiusKm} km)`}</Tooltip>
          </Circle>
        )}

        <CircleMarker
          center={center}
          radius={4}
          pathOptions={{ color: "#e2faff", fillColor: "#16a9c5", fillOpacity: 1, weight: 2 }}
        >
          <Tooltip>Tâm vùng giám sát</Tooltip>
        </CircleMarker>

        {noFlyZones && (
          <GeoJSON
            data={noFlyZones}
            style={{ color: "#ff5159", weight: 2, fillColor: "#ff3447", fillOpacity: 0.2 }}
          />
        )}

        {Object.entries(tracks).map(([uid, pts]) => {
          if (pts.length < 2) return null;
          const isSel = selectedId === uid;
          return (
            <Polyline
              key={uid}
              positions={pts.map((p) => [p.lat, p.lon] as [number, number])}
              pathOptions={{
                color: isSel ? "#58d7ed" : "#94a3b8",
                weight: isSel ? 3.5 : 2,
                opacity: isSel ? 0.95 : 0.6,
              }}
            />
          );
        })}

        {uavs.map((u) => (
          <Marker
            key={u.uav_id}
            position={[u.lat, u.lon]}
            icon={markerIcon(u.status, selectedId === u.uav_id)}
            eventHandlers={{
              click: () => onSelectUav?.(u.uav_id),
            }}
          >
            <Tooltip>{`${u.uav_id} · ${statusLabel(u.status)}`}</Tooltip>
            <Popup>
              <div className="space-y-1 text-xs">
                <div className="font-bold text-[#e8f3ff]">{u.uav_id}</div>
                <div>Trạng thái: {statusLabel(u.status)}</div>
                <div>Độ cao: {formatNum(u.alt, "m")}</div>
                <div>Pin: {formatNum(u.battery, "%")}</div>
                <div>Chế độ: {u.flight_mode}</div>
              </div>
            </Popup>
          </Marker>
        ))}

        {replayTrack && replayTrack.length > 1 && (
          <Polyline
            positions={replayTrack.map((p) => [p.lat, p.lon] as [number, number])}
            pathOptions={{ color: "#318dff", weight: 4, opacity: 0.9 }}
          />
        )}

        {replayPoint && (
          <CircleMarker
            center={[replayPoint.lat, replayPoint.lon]}
            radius={8}
            pathOptions={{ color: "#ffffff", weight: 3, fillColor: "#efb32a", fillOpacity: 1 }}
          >
            <Tooltip>Vị trí phát lại</Tooltip>
          </CircleMarker>
        )}
      </MapContainer>
    </div>
  );
}
