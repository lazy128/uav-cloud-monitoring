import { useEffect, useState } from "react";

export interface GeoJsonFeatureCollection {
  type: "FeatureCollection";
  features: Array<{
    type: "Feature";
    geometry: { type: "Polygon" | "MultiPolygon"; coordinates: unknown };
    properties?: Record<string, unknown>;
  }>;
}

export function useNoFlyZones(): GeoJsonFeatureCollection | null {
  const [zones, setZones] = useState<GeoJsonFeatureCollection | null>(null);

  useEffect(() => {
    let active = true;
    fetch("/no_fly_zones.geojson")
      .then((res) => (res.ok ? res.json() : null))
      .then((data: unknown) => {
        if (!active || !data || typeof data !== "object") return;
        const fc = data as { type?: unknown; features?: unknown };
        if (fc.type === "FeatureCollection" && Array.isArray(fc.features)) {
          const valid = fc.features.filter((f): f is GeoJsonFeatureCollection["features"][number] => {
            if (!f || typeof f !== "object") return false;
            const geom = (f as { geometry?: { type?: unknown } }).geometry;
            return geom?.type === "Polygon" || geom?.type === "MultiPolygon";
          });
          if (valid.length > 0) {
            setZones({ type: "FeatureCollection", features: valid });
          }
        }
      })
      .catch(() => {
        // Optional file; ignore if missing
      });
    return () => {
      active = false;
    };
  }, []);

  return zones;
}
