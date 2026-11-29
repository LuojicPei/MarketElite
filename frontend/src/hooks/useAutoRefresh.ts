"use client";

import { useEffect, useRef } from "react";

export const DATA_SYNCED_EVENT = "marketelite:data-synced";

export function notifyDataSynced(source = "auto"): void {
  if (typeof window === "undefined") return;
  try {
    window.dispatchEvent(
      new CustomEvent(DATA_SYNCED_EVENT, { detail: { syncedAt: Date.now(), source } })
    );
  } catch {
    // Ignore event dispatch failures
  }
}

/**
 * Visibility-aware silent background refresher.
 * - Never overlaps concurrent in-flight callbacks.
 * - Pauses automatically when `enabled` is false or browser tab is hidden.
 * - Re-triggers silently on `visibilitychange` when stale beyond `staleOnResumeMs`.
 */
export function useAutoRefresh(
  callback: () => Promise<void> | void,
  intervalMs: number,
  {
    enabled = true,
    staleOnResumeMs = 30_000,
  }: {
    enabled?: boolean;
    staleOnResumeMs?: number;
  } = {}
): void {
  const cbRef = useRef(callback);
  cbRef.current = callback;
  const inflightRef = useRef(false);
  const lastRunRef = useRef(Date.now());

  useEffect(() => {
    if (!enabled) return;

    const runSafely = async () => {
      if (typeof document !== "undefined" && document.visibilityState !== "visible") return;
      if (inflightRef.current) return;
      inflightRef.current = true;
      lastRunRef.current = Date.now();
      try {
        await cbRef.current();
      } catch {
        // Silent background refresh must never break UI state
      } finally {
        inflightRef.current = false;
      }
    };

    const timer = window.setInterval(() => {
      void runSafely();
    }, intervalMs);

    const onVisibilityChange = () => {
      if (document.visibilityState !== "visible") return;
      if (Date.now() - lastRunRef.current >= staleOnResumeMs) {
        void runSafely();
      }
    };

    if (typeof document !== "undefined") {
      document.addEventListener("visibilitychange", onVisibilityChange);
    }

    return () => {
      window.clearInterval(timer);
      if (typeof document !== "undefined") {
        document.removeEventListener("visibilitychange", onVisibilityChange);
      }
    };
  }, [intervalMs, enabled, staleOnResumeMs]);
}
