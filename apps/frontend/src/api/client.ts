import type {
  ArchiveLogContent,
  ArchiveLogItem,
  ArchiveResult,
  HistoryResponse,
  SingleCommandResponse,
  SingleCommandType,
  SwarmCommandPayload,
  SwarmCommandResponse,
} from "../types/uav";

// Kept only for the lifetime of the current tab. Never persist a shared key.
let operatorToken = "";
export function setOperatorToken(value: string) {
  operatorToken = value.trim();
}

const DEFAULT_TIMEOUT_MS = 6000;

async function requestJson<T>(url: string, init?: RequestInit, timeoutMs = DEFAULT_TIMEOUT_MS): Promise<T> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);

  try {
    const res = await fetch(url, {
      ...init,
      signal: controller.signal,
      headers: {
        ...(init?.body ? { "Content-Type": "application/json" } : {}),
        ...(operatorToken && init?.method === "POST" ? { Authorization: 'Bearer ' + operatorToken } : {}),
        ...(init?.headers ?? {}),
      },
    });

    const text = await res.text();
    let parsed: unknown = null;
    if (text) {
      try {
        parsed = JSON.parse(text);
      } catch {
        parsed = null;
      }
    }

    if (!res.ok) {
      const detail =
        parsed && typeof parsed === "object" && "detail" in parsed
          ? String((parsed as { detail: unknown }).detail)
          : res.statusText || `HTTP ${res.status}`;
      throw new Error(`API ${res.status}: ${detail}`);
    }

    if (!parsed || typeof parsed !== "object") {
      throw new Error("API không trả về đối tượng JSON hợp lệ");
    }

    return parsed as T;
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") {
      throw new Error("Quá thời gian kết nối Backend");
    }
    throw err instanceof Error ? err : new Error(String(err));
  } finally {
    clearTimeout(timer);
  }
}

export function fetchFleet(includePaths: boolean): Promise<{ total: number; uavs: unknown[]; paths?: Record<string, unknown[]> }> {
  const qs = includePaths ? "?include_paths=true" : "";
  return requestJson(`/api/uavs${qs}`);
}

export function fetchUavPath(uavId: string): Promise<{ uav_id: string; points: number; path: unknown[] }> {
  return requestJson(`/api/uavs/${encodeURIComponent(uavId)}/path`);
}

export function fetchUavHistory(
  uavId: string,
  params?: { start?: string; end?: string; max_points?: number },
): Promise<HistoryResponse> {
  const search = new URLSearchParams();
  if (params?.start) search.set("start", params.start);
  if (params?.end) search.set("end", params.end);
  if (params?.max_points) search.set("max_points", String(params.max_points));
  const qs = search.toString();
  return requestJson(`/api/uavs/${encodeURIComponent(uavId)}/history${qs ? `?${qs}` : ""}`, undefined, 10000);
}

export function sendSingleCommand(
  uavId: string,
  command: SingleCommandType,
  reason = "",
): Promise<SingleCommandResponse> {
  return requestJson(`/api/uavs/${encodeURIComponent(uavId)}/command`, {
    method: "POST",
    body: JSON.stringify({ command, reason }),
  });
}

export function sendSwarmCommand(payload: SwarmCommandPayload): Promise<SwarmCommandResponse> {
  return requestJson("/api/swarm/commands", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function archiveFlightLog(uavId: string): Promise<ArchiveResult> {
  return requestJson(`/api/logs/archive/${encodeURIComponent(uavId)}`, {
    method: "POST",
  }, 15000);
}

export function fetchLogs(): Promise<{ count: number; logs: ArchiveLogItem[] }> {
  return requestJson("/api/logs");
}

export function fetchLogContent(filename: string): Promise<ArchiveLogContent> {
  return requestJson(`/api/logs/${encodeURIComponent(filename)}`, undefined, 12000);
}

export function fetchHealthReady(): Promise<{ status: string; redis?: string; timescaledb?: string; minio?: string }> {
  return requestJson("/health/ready");
}
