"use client";

import React, { useMemo, useState } from "react";
import AtriumCanvas from "../../../features/office/atrium3d/AtriumCanvas";
import type {
  Office3DAgent,
  Office3DFloorLayer,
  Office3DRoom,
  Office3DStation,
} from "../../../features/office/office3dEngine";
import { resolveTriageBucket, type AtriumAgentState } from "../../lib/atrium/triage";
import type { AtriumSceneProps } from "./AtriumDynamicShell";
import { AtriumSceneFallback } from "./AtriumSceneFallback";

function mapOperationalState(agent: AtriumAgentState): string {
  const bucket = resolveTriageBucket(agent);
  if (bucket === "needs_you") return agent.no_progress ? "blocked" : "waiting_approval";
  if (bucket === "working") return "working";
  return agent.kernel_accepted ? "completed" : "idle";
}

function buildFloorLayersFromStream(
  agents: AtriumAgentState[],
  accentColor: string,
  redacted: boolean
): Office3DFloorLayer[] {
  const byFloor = new Map<string, AtriumAgentState[]>();
  for (const agent of agents) {
    const floorId = agent.floor_id?.trim() || "floor-1";
    const list = byFloor.get(floorId) ?? [];
    list.push(agent);
    byFloor.set(floorId, list);
  }

  if (byFloor.size === 0) {
    byFloor.set("floor-1", []);
  }

  const layers: Office3DFloorLayer[] = [];
  let floorIndex = 0;

  for (const [floorId, floorAgents] of byFloor.entries()) {
    const roomId = `${floorId}-atrium`;
    const room: Office3DRoom = {
      room_id: roomId,
      floor_id: floorId,
      name: redacted ? `Kat ${floorIndex + 1}` : `Atrium ${floorId}`,
      room_type: "atrium",
      department_slug: "executive",
      x: 40,
      y: 40,
      w: 560,
      h: 360,
      lifecycle: "active",
    };

    const stations: Office3DStation[] = [];
    const mappedAgents: Office3DAgent[] = [];

    floorAgents.forEach((agent, idx) => {
      const col = idx % 4;
      const row = Math.floor(idx / 4);
      const anchorX = 110 + col * 130;
      const anchorY = 110 + row * 110;
      const stationId = `${floorId}-st-${idx + 1}`;

      stations.push({
        station_id: stationId,
        floor_id: floorId,
        room_id: roomId,
        anchor_x: anchorX,
        anchor_y: anchorY,
        station_type: "desk",
      });

      mappedAgents.push({
        agent_instance_id: agent.agent_id,
        display_name: redacted ? agent.agent_id : agent.display_name || agent.agent_id,
        role: redacted ? "agent" : agent.role || "specialist",
        department_name: redacted ? "Atrium" : floorId,
        department_color: accentColor,
        floor_id: floorId,
        room_id: roomId,
        station_id: stationId,
        anchor_x: anchorX,
        anchor_y: anchorY,
        operational_state: mapOperationalState(agent),
        last_tokens: 0,
      });
    });

    layers.push({
      floor_id: floorId,
      floor_index: floorIndex,
      name: redacted ? `Kat ${floorIndex + 1}` : `Atrium ${floorId}`,
      lifecycle: "active",
      bounds_width: 640,
      bounds_height: 440,
      portal_anchor: { x: 320, y: 220 },
      rooms: [room],
      stations,
      agents: mappedAgents,
    });
    floorIndex += 1;
  }

  return layers;
}

/**
 * Bridges PR-3 SSE stream props (`AtriumSceneProps`) into the existing 3D
 * `AtriumCanvas` component, automatically falling back to `AtriumSceneFallback`
 * if WebGL is unavailable (RES-02). Zero fetch() calls.
 */
export function Atrium3DSceneAdapter({
  agents,
  theme,
  redacted,
  freshness = 'UNKNOWN',
}: AtriumSceneProps) {
  const [webglFallbackReason, setWebglFallbackReason] = useState<string | null>(
    null
  );
  const [selectedFloorId, setSelectedFloorId] = useState<string>("floor-1");
  const [selectedAgentId, setSelectedAgentId] = useState<string | null>(null);

  const accentColor = theme?.palette.accent ?? "#38bdf8";

  const layers = useMemo(
    () => buildFloorLayersFromStream(agents, accentColor, redacted),
    [agents, accentColor, redacted]
  );

  const activeFloorId = layers.some((l) => l.floor_id === selectedFloorId)
    ? selectedFloorId
    : (layers[0]?.floor_id ?? "floor-1");

  if (webglFallbackReason) {
    return (
      <div className="space-y-2">
        <AtriumSceneFallback
          agents={agents}
          theme={theme}
          redacted={redacted}
        />
        <p className="text-[11px] text-slate-400">
          WebGL yedek modu aktif ({webglFallbackReason}).
        </p>
      </div>
    );
  }

  return (
    <div className="min-h-[360px] overflow-hidden rounded-xl border border-slate-700/80 bg-slate-950">
      <AtriumCanvas
        layers={layers}
        selectedFloorId={activeFloorId}
        selectedAgentId={selectedAgentId}
        isSyntheticPreview={false}
        dataSource="LIVE_SNAPSHOT"
        freshness={freshness}
        onSelectAgent={(aid, fid) => {
          setSelectedAgentId(aid);
          if (fid && fid !== "hq-unified") {
            setSelectedFloorId(fid);
          }
        }}
        onSelectFloor={(fid) => {
          if (fid && fid !== "hq-unified") {
            setSelectedFloorId(fid);
          }
        }}
        onWebGLFallback={(reason) => setWebglFallbackReason(reason)}
      />
    </div>
  );
}
