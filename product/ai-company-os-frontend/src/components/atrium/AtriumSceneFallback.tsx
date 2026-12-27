"use client";

import React from "react";
import { resolveTriageBucket } from "../../lib/atrium/triage";
import type { AtriumSceneProps } from "./AtriumDynamicShell";

/**
 * Lightweight RES-02 fallback scene rendered when WebGL/Three.js is disabled
 * or until `DynamicAtriumCanvas` is wired to your existing 3D Atrium component.
 */
export function AtriumSceneFallback({
  agents,
  theme,
  redacted,
}: AtriumSceneProps) {
  const floorBg = theme?.palette.floor ?? "#1e293b";
  const accent = theme?.palette.accent ?? "#38bdf8";

  return (
    <div
      className="flex min-h-[260px] flex-col justify-between rounded-xl border border-slate-700/80 p-4"
      style={{ backgroundColor: floorBg }}
    >
      <div className="flex items-center justify-between text-xs font-medium text-slate-900">
        <span>{theme?.name ?? "Atrium 2D/Fallback Görünüm"}</span>
        <span
          className="rounded px-2 py-0.5 text-white"
          style={{ backgroundColor: accent }}
        >
          {agents.length} ajan
        </span>
      </div>

      <div className="my-4 grid grid-cols-2 gap-2 sm:grid-cols-3">
        {agents.map((agent) => {
          const bucket = resolveTriageBucket(agent);
          const dot =
            bucket === "needs_you"
              ? "#ef4444"
              : bucket === "working"
                ? "#2563eb"
                : "#10b981";
          return (
            <div
              key={agent.agent_id}
              className="flex items-center gap-2 rounded-lg bg-slate-950/85 px-2.5 py-2 text-xs text-slate-100"
            >
              <span
                className="h-2.5 w-2.5 shrink-0 rounded-full"
                style={{ backgroundColor: dot }}
              />
              <span className="truncate">
                {redacted ? agent.agent_id : agent.display_name || agent.agent_id}
              </span>
            </div>
          );
        })}
      </div>

      <p className="text-[11px] text-slate-800/80">
        RES-02 güvenli yedek sahne aktif. Mevcut 3D Three.js bileşenini{" "}
        <code>AtriumDynamicShell.tsx</code> içindeki{" "}
        <code>DynamicAtriumCanvas</code> importuna bağlayabilirsin.
      </p>
    </div>
  );
}
