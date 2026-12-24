import { describe, expect, it } from "vitest";
import { pointsToCsv } from "../utils/csv";

describe("pointsToCsv", () => {
  it("includes UTF-8 BOM and escapes formula injection", () => {
    const csv = pointsToCsv([
      { uav_id: "=1+1", lat: 10.5, lon: 106.7, distance_km: 1.35 },
    ]);
    expect(csv.startsWith("\ufeffuav_id,timestamp,lat,lon")).toBe(true);
    expect(csv).toContain("'=1+1");
    expect(csv).toContain(",1.35");
  });
});
