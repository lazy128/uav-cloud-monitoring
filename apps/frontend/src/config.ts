export interface RuntimeConfig {
  safetyCenterLat: number;
  safetyCenterLon: number;
  safetyRadiusKm: number;
  staleAfterSeconds: number;
}

declare global {
  interface Window {
    __UAV_CONFIG__?: Partial<RuntimeConfig>;
  }
}

function finiteOr(val: unknown, fallback: number): number {
  const n = typeof val === "number" ? val : Number(val);
  return Number.isFinite(n) ? n : fallback;
}

export function getRuntimeConfig(): RuntimeConfig {
  const raw = typeof window !== "undefined" ? window.__UAV_CONFIG__ : undefined;
  return {
    safetyCenterLat: finiteOr(raw?.safetyCenterLat, 10.7725),
    safetyCenterLon: finiteOr(raw?.safetyCenterLon, 106.6578),
    safetyRadiusKm: finiteOr(raw?.safetyRadiusKm, 1.2),
    staleAfterSeconds: finiteOr(raw?.staleAfterSeconds, 15),
  };
}
