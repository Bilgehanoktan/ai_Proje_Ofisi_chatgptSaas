"use client";

import { useEffect, useRef } from "react";
import { formatAtriumTabTitle, type AtriumTriageCounts } from "./triage";

/**
 * Updates browser tab title with live Needs-you / NO_PROGRESS badge and
 * restores the original title on unmount.
 */
export function useAtriumTabBadge(
  counts: AtriumTriageCounts,
  options: { baseTitle?: string; redacted?: boolean } = {}
) {
  const originalTitleRef = useRef<string | null>(null);
  const baseTitle = options.baseTitle ?? "AI Company OS — Atrium";
  const redacted = options.redacted ?? false;

  useEffect(() => {
    if (typeof document === "undefined") return;
    if (originalTitleRef.current === null) {
      originalTitleRef.current = document.title || baseTitle;
    }
    document.title = formatAtriumTabTitle(baseTitle, counts, redacted);
  }, [baseTitle, counts, redacted]);

  useEffect(() => {
    return () => {
      if (typeof document !== "undefined" && originalTitleRef.current) {
        document.title = originalTitleRef.current;
      }
    };
  }, []);
}
