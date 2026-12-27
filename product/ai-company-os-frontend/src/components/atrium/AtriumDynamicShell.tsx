"use client";

import dynamic from "next/dynamic";
import React, { useEffect, useMemo, useState } from "react";
import { createPortal } from "react-dom";
import {
  getActivityZoneColor,
  getActivityZoneShortLabel,
  resolveAgentActivityZone,
  summarizeActivityZones,
} from "../../../features/office/atrium3d/activityZones";
import {
  computeTriageCounts,
  getVisualStatusLabel,
  resolveTriageBucket,
  sortAgentsActionFirst,
  type AtriumAgentState,
} from "../../lib/atrium/triage";
import { useAtriumPip } from "../../lib/atrium/useAtriumPip";
import { useAtriumStream } from "../../lib/atrium/useAtriumStream";
import { useAtriumTabBadge } from "../../lib/atrium/useAtriumTabBadge";

export interface AtriumThemeSummary {
  pack_id: string;
  name: string;
  palette: {
    background: string;
    floor: string;
    accent: string;
    surface: string;
    text: string;
  };
}

export interface AtriumSceneProps {
  agents: AtriumAgentState[];
  theme: AtriumThemeSummary | null;
  redacted: boolean;
  freshness?: 'FRESH' | 'STALE' | 'UNKNOWN';
}

/**
 * Lazy-loaded 3D Atrium Canvas (`ssr: false`) to keep Next.js SSR clean and
 * isolate Three.js / WebGL bundle cost.
 *
 * Replace the fallback import path below with your existing 3D Atrium canvas
 * component path (e.g. `./Atrium3DCanvas`) when integrating.
 */
const DynamicAtriumCanvas = dynamic<AtriumSceneProps>(
  () =>
    import("./Atrium3DSceneAdapter").then((mod) => mod.Atrium3DSceneAdapter),
  {
    ssr: false,
    loading: () => (
      <div className="flex h-64 items-center justify-center rounded-xl border border-slate-700 bg-slate-900/80 text-sm text-slate-300">
        3D Atrium sahnesi yükleniyor...
      </div>
    ),
  }
);

function TriageSidebar({
  agents,
  redacted,
}: {
  agents: AtriumAgentState[];
  redacted: boolean;
}) {
  return (
    <div className="space-y-2">
      {redacted && (
        <div className="rounded-lg border border-amber-500/40 bg-amber-950/40 px-3 py-2 text-xs text-amber-200">
          Gizli Sunum Modu aktif (sunucu taraflı maskeleme · salt-okunur RES-06).
        </div>
      )}
      {agents.length === 0 ? (
        <p className="text-xs text-slate-400">Aktif ajan kaydı bekleniyor.</p>
      ) : (
        agents.map((agent) => {
          const bucket = resolveTriageBucket(agent);
          const zoneId = resolveAgentActivityZone(agent);
          const zoneColor = getActivityZoneColor(zoneId);
          const badgeColor =
            bucket === "needs_you"
              ? "bg-red-500/20 text-red-300 border-red-500/40"
              : bucket === "working"
                ? "bg-blue-500/20 text-blue-300 border-blue-500/40"
                : "bg-emerald-500/20 text-emerald-300 border-emerald-500/40";

          return (
            <div
              key={agent.agent_id}
              className="rounded-lg border border-slate-700/80 bg-slate-900/70 p-2.5"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="truncate text-sm font-medium text-slate-100">
                  {redacted ? agent.agent_id : agent.display_name || agent.agent_id}
                </span>
                <div className="flex shrink-0 items-center gap-1">
                  <span
                    className="rounded-full border px-1.5 py-0.5 text-[10px]"
                    style={{ borderColor: zoneColor, color: zoneColor }}
                  >
                    {getActivityZoneShortLabel(zoneId)}
                  </span>
                  <span
                    className={`rounded border px-1.5 py-0.5 text-[11px] ${badgeColor}`}
                  >
                    {getVisualStatusLabel(agent)}
                  </span>
                </div>
              </div>
              {agent.task_summary && !redacted && (
                <p className="mt-1 line-clamp-2 text-xs text-slate-400">
                  {agent.task_summary}
                </p>
              )}
            </div>
          );
        })
      )}
    </div>
  );
}

export function AtriumDynamicShell({
  apiBaseUrl = "",
}: {
  apiBaseUrl?: string;
}) {
  const [redacted, setRedacted] = useState(false);
  const [themes, setThemes] = useState<AtriumThemeSummary[]>([]);
  const [selectedThemeId, setSelectedThemeId] = useState<string>("");
  const [zoneFilter, setZoneFilter] = useState<"all" | "urgent" | "working" | "cafe_lounge" | "rag_library">("all");

  const { agents, connectionState, receivedAt, lastError } = useAtriumStream({
    apiBaseUrl,
    redacted,
  });

  const [expired,setExpired]=useState(false);
  useEffect(()=>{
    setExpired(false);
    if (!receivedAt) return;
    const timer=window.setTimeout(()=>setExpired(true),30000);
    return ()=>window.clearTimeout(timer);
  },[receivedAt]);
  const freshness = lastError || expired ? 'STALE' : !receivedAt ? 'UNKNOWN' : 'FRESH';
  const sortedAgents = useMemo(() => sortAgentsActionFirst(agents), [agents]);
  const counts = useMemo(
    () => computeTriageCounts(sortedAgents),
    [sortedAgents]
  );
  const zoneSummary = useMemo(
    () => summarizeActivityZones(sortedAgents),
    [sortedAgents]
  );
  const visibleSidebarAgents = useMemo(() => {
    if (zoneFilter === "all") return sortedAgents;
    return sortedAgents.filter((ag) => {
      const z = resolveAgentActivityZone(ag);
      if (zoneFilter === "urgent") {
        return z === "ceo_approval_gate" || z === "diagnostics_bay";
      }
      if (zoneFilter === "working") {
        return z === "department_desk" || z === "sandbox_lab" || z === "war_room";
      }
      return z === zoneFilter;
    });
  }, [sortedAgents, zoneFilter]);

  useAtriumTabBadge(counts, { redacted });
  const { pipMode, pipSupported, pipContainer, openPip } = useAtriumPip(
    counts,
    redacted
  );

  // Fetch PR-2 RES-03 validated theme catalog (offline-safe fallback on error).
  useEffect(() => {
    let active = true;
    fetch(`${apiBaseUrl}/api/v1/office/themes`, { cache: "no-store" })
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => {
        if (!active || !data?.themes?.length) return;
        setThemes(data.themes);
        setSelectedThemeId((prev) => prev || data.themes[0].pack_id);
      })
      .catch(() => {
        // RES-02: Atrium works even if theme catalog endpoint is unreachable.
      });
    return () => {
      active = false;
    };
  }, [apiBaseUrl]);

  const activeTheme = useMemo(
    () => themes.find((t) => t.pack_id === selectedThemeId) ?? null,
    [themes, selectedThemeId]
  );

  return (
    <section
      className="rounded-2xl border border-slate-800 p-4 text-slate-100"
      style={{
        backgroundColor: activeTheme?.palette.background ?? "#0f172a",
      }}
    >
      <header className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <h2 className="text-base font-semibold">AI Company OS — Atrium</h2>
          <span className="rounded bg-slate-800 px-2 py-0.5 text-xs text-slate-300">
            {connectionState === "live" && freshness==='FRESH' ? "SSE Canlı" : connectionState}
            {receivedAt && ' · Son okuma '+new Date(receivedAt).toLocaleTimeString('tr-TR')}
          </span>
          {counts.needsYou > 0 && (
            <span className="rounded bg-red-600/80 px-2 py-0.5 text-xs font-semibold text-white">
              {counts.needsYou} Onay Bekliyor
            </span>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {themes.length > 0 && (
            <select
              aria-label="Atrium Teması"
              value={selectedThemeId}
              onChange={(e) => setSelectedThemeId(e.target.value)}
              className="rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1 text-xs text-slate-200"
            >
              {themes.map((t) => (
                <option key={t.pack_id} value={t.pack_id}>
                  {t.name}
                </option>
              ))}
            </select>
          )}

          <button
            type="button"
            onClick={() => setRedacted((v) => !v)}
            className={`rounded-lg border px-3 py-1 text-xs font-medium ${
              redacted
                ? "border-amber-400 bg-amber-500/20 text-amber-200"
                : "border-slate-700 bg-slate-900 text-slate-200"
            }`}
          >
            {redacted ? "Gizli Sunum: AÇIK" : "Gizli Sunum: KAPALI"}
          </button>

          {pipSupported && (
            <button
              type="button"
              onClick={() => void openPip()}
              className="rounded-lg border border-sky-500/50 bg-sky-600/20 px-3 py-1 text-xs font-medium text-sky-200"
            >
              {pipMode === "off" ? "Pop-out (PiP)" : `PiP Kapat (${pipMode})`}
            </button>
          )}
        </div>
      </header>

      <div className="grid gap-4 lg:grid-cols-3">
        <div className="lg:col-span-2">
          <DynamicAtriumCanvas
            agents={sortedAgents}
            freshness={freshness}
            theme={activeTheme}
            redacted={redacted}
          />
        </div>
        <aside className="rounded-xl border border-slate-800 bg-slate-950/60 p-3">
          <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-400">
            Öncelik & Yaşam Alanları ({visibleSidebarAgents.length}/{sortedAgents.length})
          </h3>
          <div className="mb-2.5 flex flex-wrap gap-1">
            {([
              { id: "all", label: `Tümü (${zoneSummary.total})` },
              { id: "urgent", label: `Acil (${zoneSummary.ceo_approval_gate + zoneSummary.diagnostics_bay})` },
              { id: "working", label: `Çalışıyor (${zoneSummary.department_desk + zoneSummary.sandbox_lab + zoneSummary.war_room})` },
              { id: "cafe_lounge", label: `Kafe (${zoneSummary.cafe_lounge + zoneSummary.standby_pods})` },
              { id: "rag_library", label: `Kütüphane (${zoneSummary.rag_library})` },
            ] as const).map((tab) => (
              <button
                key={tab.id}
                type="button"
                onClick={() => setZoneFilter(tab.id)}
                className={`rounded-full border px-2 py-0.5 text-[11px] ${
                  zoneFilter === tab.id
                    ? "border-sky-400 bg-sky-500/20 text-sky-200"
                    : "border-slate-700 bg-slate-900/70 text-slate-300"
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>
          <TriageSidebar agents={visibleSidebarAgents} redacted={redacted} />
        </aside>
      </div>

      <footer className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-800/80 bg-slate-950/60 px-3 py-1.5 text-[11px] text-slate-300">
        <span>
          Yaşam Alanları: Kafe {zoneSummary.cafe_lounge} · Kütüphane {zoneSummary.rag_library} · Podlar {zoneSummary.standby_pods} · Onay Kapısı {zoneSummary.ceo_approval_gate} · Lab {zoneSummary.sandbox_lab} · Teşhis {zoneSummary.diagnostics_bay}
        </span>
        <span className="text-slate-400">RES-01 görsel yerleşim (Kernel salt-okunur)</span>
      </footer>

      {pipMode === "document_pip" &&
        pipContainer &&
        createPortal(
          <div className="min-h-screen bg-slate-950 p-3 text-slate-100">
            <h3 className="mb-2 text-sm font-semibold">
              AIOS Atrium Pop-out ({counts.needsYou} acil / {counts.working}{" "}
              aktif)
            </h3>
            <TriageSidebar agents={sortedAgents} redacted={redacted} />
          </div>,
          pipContainer
        )}
    </section>
  );
}
