import { beforeEach, describe, expect, it, vi } from "vitest";
import { act, renderHook, waitFor } from "@testing-library/react";

/* eslint-disable @typescript-eslint/no-explicit-any */

// A stable auth object: a new object per render would restart the poll.
const auth = { session: { access_token: "t" } };
vi.mock("@/lib/auth", () => ({ useAuth: () => auth }));

// Fake GET /runs/{id}/logs over `db`: rows after the `after` cursor, at most
// LOG_PAGE_SIZE per response, like the backend.
const db: any[] = [];
const requests: string[] = [];
let failNext = 0;

function row(n: number, extra: Record<string, unknown> = {}) {
  return { id: `id-${String(n).padStart(6, "0")}`, created_at: "2026-12-31T10:00:00+00:00", log_type: "log", ...extra };
}

import { useLogs, LOG_PAGE_SIZE, LOG_POLL_MS } from "@/lib/hooks/use-logs";
import { MAX_ACTIVITY_ENTRIES, MAX_LOG_ENTRIES } from "@/lib/logs";

describe("useLogs", () => {
  beforeEach(() => {
    db.length = 0;
    requests.length = 0;
    failNext = 0;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        requests.push(url);
        if (failNext > 0) {
          failNext -= 1;
          return new Response("{}", { status: 502 });
        }
        const after = new URL(url, "http://x").searchParams.get("after");
        const from = after ? db.findIndex((r) => `${r.created_at},${r.id}` === after) + 1 : 0;
        return new Response(JSON.stringify({ logs: db.slice(from, from + LOG_PAGE_SIZE) }));
      })
    );
  });

  it("caps logs and activity", async () => {
    const total = MAX_LOG_ENTRIES + 500;
    for (let i = 0; i < total; i++) db.push(row(i, { message: `line ${i}` }));
    for (let i = 0; i < MAX_ACTIVITY_ENTRIES + 10; i++)
      db.push(row(total + i, { log_type: "ui_update", metadata: { activity: { id: i } } }));

    const { result } = renderHook(() => useLogs("run-1"));

    await waitFor(() => expect(result.current.activity).toHaveLength(MAX_ACTIVITY_ENTRIES));
    expect(result.current.logs).toHaveLength(MAX_LOG_ENTRIES);
    expect(result.current.logs.at(-1)?.msg).toBe(`line ${total - 1}`);
  });

  it("labels ErrorEvent rows by code and marks non-fatal ones as warnings", async () => {
    db.push(
      row(1, {
        log_type: "error",
        agent_name: "architect",
        message: "Error [REPO_SYNC_FAILED]: using the cached copy",
        metadata: { error_code: "REPO_SYNC_FAILED", message: "using the cached copy", fatal: false },
      }),
      row(2, {
        log_type: "error",
        agent_name: "system",
        message: "Error [SOMETHING_NEW]: boom",
        metadata: { error_code: "SOMETHING_NEW", message: "boom", fatal: true },
      })
    );
    const { result } = renderHook(() => useLogs("run-2"));

    await waitFor(() => expect(result.current.logs).toHaveLength(3));
    const [sync, unknown] = result.current.logs.slice(-2);
    expect(sync).toMatchObject({
      msg: "Warning: Repository update failed [REPO_SYNC_FAILED]: using the cached copy",
      color: "text-amber-400",
    });
    expect(sync.help).toMatch(/Not a run failure/);
    expect(unknown).toMatchObject({
      msg: "Unrecognised error [SOMETHING_NEW]: boom",
      color: "text-red-400",
    });
  });

  it(
    "pages through the history, then picks up only new rows on the next poll",
    async () => {
      for (let i = 0; i < LOG_PAGE_SIZE + 1; i++) db.push(row(i, { message: `old ${i}` }));
      db.push(row(LOG_PAGE_SIZE + 1, { log_type: "ui_update", metadata: { systemHealth: { tokensUsed: 7 } } }));
      const { result } = renderHook(() => useLogs("run-3"));
      await waitFor(() => expect(result.current.systemHealth.tokensUsed).toBe(7));
      expect(result.current.logs).toHaveLength(1 + LOG_PAGE_SIZE + 1); // "Connecting..." + history

      db.push(row(LOG_PAGE_SIZE + 2, { message: "live" }));
      await waitFor(() => expect(result.current.logs.at(-1)?.msg).toBe("live"), {
        timeout: LOG_POLL_MS + 2000,
      });
      expect(result.current.logs).toHaveLength(1 + LOG_PAGE_SIZE + 2);
      expect(result.current.systemHealth.tokensUsed).toBe(7);
      expect(requests.at(-1)).toContain(
        `/runs/run-3/logs?after=${encodeURIComponent(`2026-12-31T10:00:00+00:00,${row(LOG_PAGE_SIZE + 1).id}`)}`
      );
    },
    LOG_POLL_MS + 5000
  );

  it(
    "reports a failed poll once and recovers on the next one",
    async () => {
      failNext = 1;
      db.push(row(1, { message: "after the outage" }));
      const { result } = renderHook(() => useLogs("run-4"));
      await waitFor(() => expect(result.current.logs.at(-1)?.msg).toBe("Failed to load logs: Backend returned HTTP 502"));
      await waitFor(() => expect(result.current.logs.at(-1)?.msg).toBe("after the outage"), {
        timeout: LOG_POLL_MS + 2000,
      });
    },
    LOG_POLL_MS + 5000
  );

  it("caps locally added logs", () => {
    const { result } = renderHook(() => useLogs(null));
    act(() => {
      for (let i = 0; i < MAX_LOG_ENTRIES + 5; i++) {
        result.current.addLog({ time: "", agent: "System", msg: String(i), color: "" });
      }
    });
    expect(result.current.logs).toHaveLength(MAX_LOG_ENTRIES);
  });
});
