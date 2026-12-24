import { afterEach, describe, expect, it, vi } from "vitest";
import { fetchFleet, sendSingleCommand, sendSwarmCommand } from "../api/client";

describe("API client", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("calls GET /api/uavs?include_paths=true", async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      text: async () => JSON.stringify({ total: 0, uavs: [], paths: {} }),
    });
    vi.stubGlobal("fetch", fetchMock);

    await fetchFleet(true);
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/uavs?include_paths=true",
      expect.objectContaining({ signal: expect.any(AbortSignal) }),
    );
  });

  it("calls POST /api/uavs/{id}/command with exact schema", async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      text: async () =>
        JSON.stringify({
          status: "command_sent",
          command_id: "cmd-1",
          uav_id: "UAV-01",
          command: "RTH",
        }),
    });
    vi.stubGlobal("fetch", fetchMock);

    const res = await sendSingleCommand("UAV-01", "RTH", "low battery");
    expect(res.status).toBe("command_sent");
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/uavs/UAV-01/command",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({ command: "RTH", reason: "low battery" }),
      }),
    );
  });

  it("calls POST /api/swarm/commands and surfaces HTTP 503 errors", async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: false,
      status: 503,
      statusText: "Service Unavailable",
      text: async () => JSON.stringify({ detail: "Redis unavailable" }),
    });
    vi.stubGlobal("fetch", fetchMock);

    await expect(sendSwarmCommand({ command: "SWARM_RTH" })).rejects.toThrow(
      "API 503: Redis unavailable",
    );
  });
});
