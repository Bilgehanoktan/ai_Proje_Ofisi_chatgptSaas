"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import type { AtriumTriageCounts } from "./triage";

export type AtriumPipMode = "off" | "document_pip" | "video_pip";

interface DocumentPictureInPictureApi {
  requestWindow: (options?: {
    width?: number;
    height?: number;
  }) => Promise<Window>;
  window: Window | null;
}

declare global {
  interface Window {
    documentPictureInPicture?: DocumentPictureInPictureApi;
  }
}

function copyStylesToPipWindow(sourceDoc: Document, targetDoc: Document) {
  for (const sheet of Array.from(sourceDoc.styleSheets)) {
    try {
      const rules = Array.from(sheet.cssRules)
        .map((rule) => rule.cssText)
        .join("\n");
      const styleEl = targetDoc.createElement("style");
      styleEl.textContent = rules;
      targetDoc.head.appendChild(styleEl);
    } catch {
      if (sheet.href) {
        const linkEl = targetDoc.createElement("link");
        linkEl.rel = "stylesheet";
        linkEl.href = sheet.href;
        targetDoc.head.appendChild(linkEl);
      }
    }
  }
}

function drawVideoPipHud(
  ctx: CanvasRenderingContext2D,
  counts: AtriumTriageCounts,
  redacted: boolean
) {
  const { width, height } = ctx.canvas;
  ctx.fillStyle = "#0f172a";
  ctx.fillRect(0, 0, width, height);

  ctx.fillStyle = "#e2e8f0";
  ctx.font = "bold 16px system-ui, sans-serif";
  ctx.fillText(
    redacted ? "AIOS Atrium [GİZLİ]" : "AIOS Atrium HUD",
    16,
    28
  );

  const cards = [
    { label: "Needs you", value: counts.needsYou, color: "#ef4444" },
    { label: "Working", value: counts.working, color: "#3b82f6" },
    { label: "Finished", value: counts.finished, color: "#10b981" },
  ];

  cards.forEach((card, idx) => {
    const x = 16 + idx * 104;
    ctx.fillStyle = "#1e293b";
    ctx.fillRect(x, 46, 94, 72);
    ctx.fillStyle = card.color;
    ctx.fillRect(x, 46, 94, 4);
    ctx.fillStyle = "#f8fafc";
    ctx.font = "bold 24px system-ui, sans-serif";
    ctx.fillText(String(card.value), x + 12, 84);
    ctx.fillStyle = "#94a3b8";
    ctx.font = "11px system-ui, sans-serif";
    ctx.fillText(card.label, x + 12, 106);
  });

  ctx.fillStyle = counts.stalled > 0 ? "#f59e0b" : "#64748b";
  ctx.font = "12px system-ui, sans-serif";
  ctx.fillText(
    counts.stalled > 0
      ? `NO_PROGRESS uyarısı: ${counts.stalled} ajan`
      : "Tüm aktif ajanlar ilerliyor",
    16,
    144
  );
}

/**
 * Dual-mode Picture-in-Picture pop-out hook:
 * 1. Primary: Document Picture-in-Picture (interactive React portal)
 * 2. Fallback: Canvas -> Video Picture-in-Picture mini-HUD
 */
export function useAtriumPip(
  counts: AtriumTriageCounts,
  redacted: boolean
) {
  const [pipMode, setPipMode] = useState<AtriumPipMode>("off");
  const [pipContainer, setPipContainer] = useState<HTMLElement | null>(null);

  const pipWindowRef = useRef<Window | null>(null);
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  const [supported, setSupported] = useState({document: false, video: false});
  useEffect(() => {
    setSupported({document: Boolean(window.documentPictureInPicture), video: Boolean(document.pictureInPictureEnabled)});
  }, []);
  const hasDocumentPip = supported.document;
  const hasVideoPip = supported.video;

  const closePip = useCallback(async () => {
    if (pipWindowRef.current && !pipWindowRef.current.closed) {
      pipWindowRef.current.close();
      pipWindowRef.current = null;
    }
    if (
      typeof document !== "undefined" &&
      document.pictureInPictureElement &&
      typeof document.exitPictureInPicture === "function"
    ) {
      try {
        await document.exitPictureInPicture();
      } catch {
        // Already exited.
      }
    }
    if (videoRef.current) {
      const stream = videoRef.current.srcObject as MediaStream | null;
      stream?.getTracks().forEach((track) => track.stop());
      videoRef.current.srcObject = null;
      videoRef.current.remove();
      videoRef.current = null;
    }
    canvasRef.current = null;
    setPipContainer(null);
    setPipMode("off");
  }, []);

  const openPip = useCallback(async () => {
    if (pipMode !== "off") {
      await closePip();
      return;
    }

    // 1. Primary: Document Picture-in-Picture
    if (window.documentPictureInPicture) {
      try {
        const pipWin = await window.documentPictureInPicture.requestWindow({
          width: 360,
          height: 460,
        });
        copyStylesToPipWindow(document, pipWin.document);
        pipWin.document.title = "AIOS Atrium — Pop-out";
        const mount = pipWin.document.createElement("div");
        mount.id = "aios-atrium-pip-root";
        pipWin.document.body.appendChild(mount);

        pipWin.addEventListener("pagehide", () => {
          pipWindowRef.current = null;
          setPipContainer(null);
          setPipMode("off");
        });

        pipWindowRef.current = pipWin;
        setPipContainer(mount);
        setPipMode("document_pip");
        return;
      } catch {
        // Fall through to Video PiP fallback if Document PiP fails.
      }
    }

    // 2. Fallback: Canvas -> Video Picture-in-Picture
    if (hasVideoPip) {
      const canvas = document.createElement("canvas");
      canvas.width = 340;
      canvas.height = 164;
      const ctx = canvas.getContext("2d");
      if (!ctx || typeof canvas.captureStream !== "function") return;

      drawVideoPipHud(ctx, counts, redacted);
      const video = document.createElement("video");
      video.muted = true;
      video.playsInline = true;
      video.style.position = "fixed";
      video.style.opacity = "0";
      video.style.pointerEvents = "none";
      video.srcObject = canvas.captureStream(2);
      document.body.appendChild(video);

      await video.play();
      video.addEventListener("leavepictureinpicture", () => {
        void closePip();
      });
      await video.requestPictureInPicture();

      canvasRef.current = canvas;
      videoRef.current = video;
      setPipMode("video_pip");
    }
  }, [closePip, counts, hasVideoPip, pipMode, redacted]);

  // Keep Video PiP canvas HUD fresh whenever counts or redacted flag changes.
  useEffect(() => {
    if (pipMode !== "video_pip" || !canvasRef.current) return;
    const ctx = canvasRef.current.getContext("2d");
    if (ctx) {
      drawVideoPipHud(ctx, counts, redacted);
    }
  }, [counts, pipMode, redacted]);

  useEffect(() => {
    return () => {
      void closePip();
    };
  }, [closePip]);

  return {
    pipMode,
    pipSupported: hasDocumentPip || hasVideoPip,
    pipContainer,
    openPip,
    closePip,
  };
}
