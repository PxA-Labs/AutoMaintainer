"use client";

import { useState, useEffect, useCallback, useRef } from "react";
import { useAuth } from "@/lib/auth";
import { getBackendUrl } from "@/lib/config";
import type { LogEntry } from "./use-agent-run";
import { appendCapped, prependCapped } from "@/lib/logs";
import { formatRunErrorLog } from "@/lib/run-errors";

/* eslint-disable @typescript-eslint/no-explicit-any */

interface LogsState {
  logs: LogEntry[];
  systemHealth: { latency: number; tokensUsed: number };
  pipeline: any[];
  activity: any[];
  agentStatus: Record<string, string>;
}

/** How often the run's new log rows are polled from GET /runs/{id}/logs. */
export const LOG_POLL_MS = 2000;
/** Rows per response; matches RUN_LOGS_PAGE in backend/main.py. */
export const LOG_PAGE_SIZE = 500;

const DEFAULT_AGENT_STATUS: Record<string, string> = {
  Architect: "idle",
  Visionary: "idle",
  Reviewer: "idle",
  Implementer: "idle",
  Maintainer: "idle",
};

const INITIAL_LOG: LogEntry = {
  time: "00:00:00",
  agent: "System",
  msg: "Connecting to backend...",
  color: "text-muted",
};

export function useLogs(activeRunId: string | null) {
  const [logs, setLogs] = useState<LogEntry[]>([INITIAL_LOG]);
  const [systemHealth, setSystemHealth] = useState({
    latency: 0,
    tokensUsed: 0,
  });
  const [pipeline, setPipeline] = useState<any[]>([]);
  const [activity, setActivity] = useState<any[]>([]);
  const [agentStatus, setAgentStatus] =
    useState<Record<string, string>>(DEFAULT_AGENT_STATUS);

  const addLog = useCallback((entry: LogEntry) => {
    setLogs((prev) => appendCapped(prev, [entry]));
  }, []);

  const resetState = useCallback(() => {
    setLogs([INITIAL_LOG]);
    setPipeline([]);
    setActivity([]);
    setAgentStatus(DEFAULT_AGENT_STATUS);
    setSystemHealth({ latency: 0, tokensUsed: 0 });
  }, []);

  // The token is read at each poll, so an hourly refresh does not restart
  // (and reload) the log view.
  const { session } = useAuth();
  const token = session?.access_token ?? null;
  const tokenRef = useRef(token);
  useEffect(() => {
    tokenRef.current = token;
  }, [token]);
  const signedIn = token !== null;

  // Poll GET /runs/{id}/logs: the whole history first, then new rows.
  useEffect(() => {
    if (!activeRunId || !signedIn) return;

    let isMounted = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let cursor: string | null = null;
    let failing = false;
    setSystemHealth({ latency: 0, tokensUsed: 0 });
    setLogs([
      {
        time: new Date().toLocaleTimeString(),
        agent: "System",
        msg: "Connecting...",
        color: "text-muted",
      },
    ]);
    setPipeline([]);
    setActivity([]);
    setAgentStatus({ ...DEFAULT_AGENT_STATUS });

    const processRows = (rows: any[]) => {
      const newLogs: LogEntry[] = [];
      let tokens = 0;
      let latency: number | null = null;
      for (const row of rows) {
        if (row.log_type === "ui_update") {
          const msgData = row.metadata || {};
          if (msgData.systemHealth) {
            tokens += msgData.systemHealth.tokensUsed || 0;
            if (
              msgData.systemHealth.latency !== undefined &&
              msgData.systemHealth.latency !== null
            ) {
              latency = msgData.systemHealth.latency;
            }
          }
          if (msgData.agentStatus)
            setAgentStatus((prev) => ({ ...prev, ...msgData.agentStatus }));
          if (msgData.pipeline) {
            setPipeline((prev) => {
              const exists = prev.find((p) => p.id === msgData.pipeline.id);
              if (exists)
                return prev.map((p) =>
                  p.id === msgData.pipeline.id ? msgData.pipeline : p
                );
              return [msgData.pipeline, ...prev];
            });
          }
          if (msgData.activity)
            setActivity((prev) => prependCapped(prev, msgData.activity));
        } else {
          const date = new Date(row.created_at || Date.now());
          const logEntry: LogEntry = {
            time: date.toLocaleTimeString(),
            agent: row.agent_name || "System",
            msg: row.message || "",
            color: row.color || "text-zinc-400",
          };
          // ErrorEvent rows: show the code's label and help text rather than
          // only "Error [CODE]: ...", and tell warnings from run failures.
          if (row.log_type === "error" && row.metadata?.error_code !== undefined) {
            Object.assign(logEntry, formatRunErrorLog(row.metadata, logEntry.msg));
          }
          newLogs.push(logEntry);
        }
      }
      if (tokens > 0 || latency !== null) {
        setSystemHealth((prev) => ({
          latency: latency ?? prev.latency,
          tokensUsed: prev.tokensUsed + tokens,
        }));
      }
      if (newLogs.length > 0) setLogs((prev) => appendCapped(prev, newLogs));
    };

    const poll = async () => {
      try {
        // Page until a short page: the first poll loads the whole history,
        // and tokensUsed needs every ui_update row.
        for (;;) {
          // An empty cursor means "from the start".
          const res = await fetch(
            `${getBackendUrl()}/runs/${encodeURIComponent(activeRunId)}/logs?after=${encodeURIComponent(cursor ?? "")}`,
            { headers: { Authorization: `Bearer ${tokenRef.current}` } }
          );
          if (!isMounted) return;
          if (!res.ok) throw new Error(`Backend returned HTTP ${res.status}`);
          const rows: any[] = (await res.json())?.logs ?? [];
          if (!isMounted) return;
          processRows(rows);
          const last = rows.at(-1);
          if (last) cursor = `${last.created_at},${last.id}`;
          if (rows.length < LOG_PAGE_SIZE) break;
        }
        failing = false;
      } catch (err) {
        if (!isMounted) return;
        // Report once per outage, not on every poll; keep retrying.
        if (!failing) {
          console.error("Error fetching logs:", err);
          setLogs((prev) =>
            appendCapped(prev, [
              {
                time: new Date().toLocaleTimeString(),
                agent: "System",
                msg: `Failed to load logs: ${err instanceof Error ? err.message : String(err)}`,
                color: "text-red-400",
              },
            ])
          );
        }
        failing = true;
      }
      // shortcut: also polls a finished run while it is on screen (one indexed
      // query per tab every LOG_POLL_MS); stop on a terminal status if that matters.
      if (isMounted) timer = setTimeout(poll, LOG_POLL_MS);
    };
    poll();

    return () => {
      isMounted = false;
      clearTimeout(timer);
    };
  }, [activeRunId, signedIn]);

  const state: LogsState = {
    logs,
    systemHealth,
    pipeline,
    activity,
    agentStatus,
  };

  return { ...state, addLog, resetState };
}
