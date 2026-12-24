import type { TrackPoint } from "../types/uav";

const CSV_FIELDS: (keyof TrackPoint)[] = [
  "uav_id",
  "timestamp",
  "lat",
  "lon",
  "alt",
  "speed",
  "battery",
  "status",
  "distance_km",
];

function escapeCsvCell(raw: unknown): string {
  if (raw === null || raw === undefined) return "";
  let str = String(raw);
  if (/^[=+\-@\t\r]/.test(str)) {
    str = `'${str}`;
  }
  if (/[",\n\r]/.test(str)) {
    return `"${str.replace(/"/g, '""')}"`;
  }
  return str;
}

export function pointsToCsv(points: TrackPoint[]): string {
  const header = CSV_FIELDS.join(",");
  const rows = points.map((pt) =>
    CSV_FIELDS.map((field) => escapeCsvCell(pt[field])).join(","),
  );
  return `\ufeff${[header, ...rows].join("\n")}\n`;
}
