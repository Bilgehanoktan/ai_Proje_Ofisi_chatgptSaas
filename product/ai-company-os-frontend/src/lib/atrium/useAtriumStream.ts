"use client";

import { useEffect, useRef, useState } from "react";
import type { AtriumAgentState } from "./triage";

export type AtriumConnectionState =
  | "connecting"
  | "live"
  | "fallback_polling"
  | "disconnected";

export interface AtriumProjectionPayload {
  seq?: number;
  redacted?: boolean;
  policy?: string;
  agents?: AtriumAgentState[];
  floors?: unknown[];
  updated_at?: string;
}

export interface UseAtriumStreamOptions {
  apiBaseUrl?: string;
  redacted?: boolean;
  pollFallbackMs?: number;
}

function normalizeStreamAgent(raw: Record<string, unknown>, idx: number): AtriumAgentState {
  const agentId =
    (typeof raw.agent_id === "string" && raw.agent_id.trim()) ||
    (typeof raw.agent_instance_id === "string" && raw.agent_instance_id.trim()) ||
    `agent-${idx + 1}`;
  const status =
    (typeof raw.status === "string" && raw.status.trim()) ||
    (typeof raw.operational_state === "string" && raw.operational_state.trim()) ||
    (typeof raw.ui_state === "string" && raw.ui_state.trim()) ||
    "IDLE";
  const displayName =
    typeof raw.display_name === "string" && raw.display_name.trim()
      ? raw.display_name
      : agentId;
  return {
    ...(raw as Partial<AtriumAgentState>),
    agent_id: agentId,
    display_name: displayName,
    status,
    floor_id:
      typeof raw.floor_id === "string" && raw.floor_id.trim()
        ? raw.floor_id
        : "floor-0",
  };
}

function normalizeProjectionPayload(raw: AtriumProjectionPayload): AtriumProjectionPayload {
  if (!raw || !Array.isArray(raw.agents)) throw new Error('MISSING_AGENTS');
  const rawAgents = raw.agents;
  return {
    ...raw,
    agents: rawAgents.map((item, idx) =>
      normalizeStreamAgent((item ?? {}) as unknown as Record<string, unknown>, idx)
    ),
  };
}

/**
 * Connects to PR-1 SSE endpoint `/api/v1/office/stream?redacted=<bool>` with
 * automatic RES-02 fallback polling to `/api/v1/office/projection`.
 */
export function useAtriumStream(options: UseAtriumStreamOptions = {}) {
  const {
    apiBaseUrl = "",
    redacted = false,
    pollFallbackMs = 5000,
  } = options;

  const [projection, setProjection] = useState<AtriumProjectionPayload | null>(
    null
  );
  const [connectionState, setConnectionState] =
    useState<AtriumConnectionState>("connecting");
  const [lastError, setLastError] = useState<string | null>(null);
  const [receivedAt, setReceivedAt] = useState<number | null>(null);
  const pollTimerRef = useRef<number | null>(null);

  useEffect(() => {
    let active = true;
    setProjection(null);
    setReceivedAt(null);
    setLastError(null);
    let eventSource: EventSource | null = null;

    const query = redacted ? "?redacted=true" : "?redacted=false";
    const streamUrl = `${apiBaseUrl}/api/v1/office/stream${query}`;
    const snapshotUrl = `${apiBaseUrl}/api/v1/office/projection${query}`;

    const stopPolling = () => {
      if (pollTimerRef.current !== null) {
        window.clearInterval(pollTimerRef.current);
        pollTimerRef.current = null;
      }
    };

    const fetchSnapshot = async () => {
      try {
        const res = await fetch(snapshotUrl, {
          cache: "no-store",
          credentials: "same-origin",
        });
        if (!res.ok) {
          throw new Error(`HTTP ${res.status}`);
        }
        const data = normalizeProjectionPayload(
          (await res.json()) as AtriumProjectionPayload
        );
        if (active) {
          setReceivedAt(Date.now());
          setProjection(data);
          setLastError(null);
        }
      } catch (err) {
        if (active) {
          setLastError(err instanceof Error ? err.message : "Snapshot error");
        }
      }
    };

    const startFallbackPolling = () => {
      if (!active || pollTimerRef.current !== null) return;
      setConnectionState("fallback_polling");
      void fetchSnapshot();
      pollTimerRef.current = window.setInterval(() => {
        void fetchSnapshot();
      }, pollFallbackMs);
    };

    const handlePayload = (raw: string) => {
      try {
        const parsed = normalizeProjectionPayload(
          JSON.parse(raw) as AtriumProjectionPayload
        );
        if (active) {
          setReceivedAt(Date.now());
          setProjection(parsed);
          setConnectionState("live");
          setLastError(null);
        }
      } catch {
        if (active) setLastError('INVALID_PROJECTION');
      }
    };

    if (typeof window !== "undefined" && typeof EventSource !== "undefined") {
      setConnectionState("connecting");
      eventSource = new EventSource(streamUrl, { withCredentials: true });

      eventSource.addEventListener("resync", (evt) => {
        stopPolling();
        handlePayload((evt as MessageEvent).data);
      });

      eventSource.addEventListener("projection", (evt) => {
        stopPolling();
        handlePayload((evt as MessageEvent).data);
      });

      eventSource.onmessage = (evt) => {
        stopPolling();
        handlePayload(evt.data);
      };

      eventSource.onerror = () => {
        if (!active) return;
        eventSource?.close();
        eventSource = null;
        startFallbackPolling();
      };
    } else {
      startFallbackPolling();
    }

    return () => {
      active = false;
      stopPolling();
      eventSource?.close();
      setConnectionState("disconnected");
    };
  }, [apiBaseUrl, redacted, pollFallbackMs]);

  return {
    projection,
    agents: projection?.agents ?? [],
    connectionState,
    receivedAt,
    lastError,
  };
}
