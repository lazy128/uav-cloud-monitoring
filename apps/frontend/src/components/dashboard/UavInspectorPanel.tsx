import { useState } from "react";
import type { UAVRecord } from "../../types/uav";
import { SingleCommandPanel } from "./SingleCommandPanel";
import { SwarmCommandPanel } from "./SwarmCommandPanel";
import { TelemetryHud } from "./TelemetryHud";

interface UavInspectorPanelProps {
  uavs: UAVRecord[];
  selectedId: string;
  onSelectUav: (id: string) => void;
  error: string | null;
  onCommandSent?: () => void;
}

type InspectorTab = "hud" | "single" | "swarm";

export function UavInspectorPanel({
  uavs,
  selectedId,
  onSelectUav,
  error,
  onCommandSent,
}: UavInspectorPanelProps) {
  const [tab, setTab] = useState<InspectorTab>("hud");

  return (
    <div className="rounded-xl border border-[#223d5b] bg-[#11243a]/90 p-4 space-y-3">
      <div className="grid grid-cols-3 rounded-lg border border-[#223d5b] bg-[#081421] p-0.5 text-xs">
        <button
          type="button"
          onClick={() => setTab("hud")}
          className={`rounded-md py-1.5 font-medium transition ${
            tab === "hud" ? "bg-[#1687ff] text-white" : "text-[#97b1cc] hover:text-white"
          }`}
        >
          Thông số
        </button>
        <button
          type="button"
          onClick={() => setTab("single")}
          className={`rounded-md py-1.5 font-medium transition ${
            tab === "single" ? "bg-[#1687ff] text-white" : "text-[#97b1cc] hover:text-white"
          }`}
        >
          Điều khiển
        </button>
        <button
          type="button"
          onClick={() => setTab("swarm")}
          className={`rounded-md py-1.5 font-medium transition ${
            tab === "swarm" ? "bg-[#1687ff] text-white" : "text-[#97b1cc] hover:text-white"
          }`}
        >
          Bầy đàn
        </button>
      </div>

      {tab === "hud" && (
        <TelemetryHud uavs={uavs} selectedId={selectedId} onSelectUav={onSelectUav} embedded />
      )}
      {tab === "single" && (
        <SingleCommandPanel
          uavs={uavs}
          selectedId={selectedId}
          onSelectUav={onSelectUav}
          error={error}
          onCommandSent={onCommandSent}
          embedded
        />
      )}
      {tab === "swarm" && (
        <SwarmCommandPanel uavs={uavs} error={error} onCommandSent={onCommandSent} embedded />
      )}
    </div>
  );
}
