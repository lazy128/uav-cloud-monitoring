import { describe, expect, it } from "vitest";
import { computeFleetStats, normalizePoints, normalizeUavs } from "../utils/normalize";

describe("normalizeUavs", () => {
  it("classifies fresh, warning, and stale UAVs and maps last_ack_status", () => {
    const payload = {
      uavs: [
        {
          uav_id: "UAV-01",
          lat: "10.7725",
          lon: "106.6578",
          status: "NORMAL",
          timestamp: "1000",
          battery: "95",
          distance_km: "0.0",
          last_ack_status: "ACCEPTED",
          last_command: "RTH",
        },
        {
          uav_id: "UAV-02",
          lat: 10.8,
          lon: 106.7,
          status: "WARNING_OFF_TRACK",
          timestamp: 1010,
          distance_km: 1.52,
        },
        {
          uav_id: "UAV-03",
          lat: "invalid",
          lon: 106.7,
          timestamp: 1010,
        },
      ],
    };

    const fleet = normalizeUavs(payload, 1020, 15);
    expect(fleet).toHaveLength(2);
    expect(fleet[0].status).toBe("STALE");
    expect(fleet[0].ack_status).toBe("ACCEPTED");
    expect(fleet[0].last_command).toBe("RTH");
    expect(fleet[1].status).toBe("WARNING_OFF_TRACK");
    expect(computeFleetStats(fleet)).toEqual({
      total: 1,
      normal: 0,
      warning: 1,
      stale: 1,
    });
  });

  it("maps SAFE to NORMAL", () => {
    const fleet = normalizeUavs(
      { uavs: [{ uav_id: "UAV-10", lat: 10.77, lon: 106.66, status: "SAFE", timestamp: 1000 }] },
      1001,
      15,
    );
    expect(fleet[0].status).toBe("NORMAL");
  });

  it("rejects malformed payloads", () => {
    expect(() => normalizeUavs({ devices: [] }, 1000, 15)).toThrow();
  });
});

describe("normalizePoints", () => {
  it("supports points, path, and array shapes and filters invalid coords", () => {
    const valid = { lat: "10.5", lon: "106.7", alt: "80" };
    const invalid = { lat: 150, lon: 106.7 };
    expect(normalizePoints({ path: [valid, invalid] })).toEqual(
      normalizePoints({ points: [valid] }),
    );
    expect(normalizePoints([valid])[0].alt).toBe(80);
  });
});
