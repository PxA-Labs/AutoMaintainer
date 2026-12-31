import { beforeEach, describe, expect, it, vi } from "vitest";
import { act, renderHook, waitFor } from "@testing-library/react";

/* eslint-disable @typescript-eslint/no-explicit-any */

// Fake Supabase client: the history query reads `db` (capped at 1000 rows per
// request, like PostgREST's max_rows), and the realtime callbacks are captured
// so the test can report a channel status and push rows.
const db: any[] = [];
const realtime: { push?: (row: any) => void; status?: (s: string) => void } = {};
const client = {
  from: () => {
    let from = 0;
    let to = 999;
    const q: any = {
      select: () => q,
      eq: () => q,
      order: () => q,
      range: (a: number, b: number) => {
        from = a;
        to = Math.min(b, a + 999);
        return q;
      },
      then: (resolve: (r: unknown) => void) =>
        resolve({ data: db.slice(from, to + 1), error: null }),
    };
    return q;
  },
  channel: () => {
    const ch: any = {
      on: (_type: string, _filter: unknown, cb: (p: any) => void) => {
        realtime.push = (row) => cb({ new: row });
        return ch;
      },
      subscribe: (cb: (s: string) => void) => {
        realtime.status = cb;
        return ch;
      },
    };
    return ch;
  },
  removeChannel: vi.fn(),
};
vi.mock("@/lib/supabase", () => ({ getBrowserClient: () => client }));

import { useLogs } from "@/lib/hooks/use-logs";
import { MAX_ACTIVITY_ENTRIES, MAX_LOG_ENTRIES } from "@/lib/logs";

describe("useLogs", () => {
  beforeEach(() => {
    db.length = 0;
    realtime.push = undefined;
    realtime.status = undefined;
  });

  it("caps realtime logs and activity", async () => {
    const { result } = renderHook(() => useLogs("run-1"));
    await waitFor(() => expect(realtime.push).toBeDefined());
    // Let the (empty) history replay finish so rows are applied, not buffered.
    await act(async () => realtime.status!("SUBSCRIBED"));

    const total = MAX_LOG_ENTRIES + 500;
    await act(async () => {
      for (let i = 0; i < total; i++) {
        realtime.push!({ id: `l${i}`, log_type: "log", message: `line ${i}` });
      }
      for (let i = 0; i < MAX_ACTIVITY_ENTRIES + 10; i++) {
        realtime.push!({ id: `a${i}`, log_type: "ui_update", metadata: { activity: { id: i } } });
      }
    });

    expect(result.current.logs).toHaveLength(MAX_LOG_ENTRIES);
    expect(result.current.logs.at(-1)?.msg).toBe(`line ${total - 1}`);
    expect(result.current.activity).toHaveLength(MAX_ACTIVITY_ENTRIES);
  });

  it("labels ErrorEvent rows by code and marks non-fatal ones as warnings", async () => {
    const { result } = renderHook(() => useLogs("run-2"));
    await waitFor(() => expect(realtime.push).toBeDefined());
    await act(async () => realtime.status!("SUBSCRIBED"));

    await act(async () => {
      realtime.push!({
        id: "e1",
        log_type: "error",
        agent_name: "architect",
        message: "Error [REPO_SYNC_FAILED]: using the cached copy",
        metadata: { error_code: "REPO_SYNC_FAILED", message: "using the cached copy", fatal: false },
      });
      realtime.push!({
        id: "e2",
        log_type: "error",
        agent_name: "system",
        message: "Error [SOMETHING_NEW]: boom",
        metadata: { error_code: "SOMETHING_NEW", message: "boom", fatal: true },
      });
    });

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

  it("loads all history, including rows written before the channel was ready (#726)", async () => {
    for (let i = 0; i < 1000; i++) db.push({ id: `h${i}`, log_type: "log", message: `old ${i}` });
    const { result } = renderHook(() => useLogs("run-3"));
    await waitFor(() => expect(realtime.status).toBeDefined());

    await act(async () => {}); // the first history load finishes
    db.push({ id: "t", log_type: "ui_update", metadata: { systemHealth: { tokensUsed: 7 } } });
    db.push({ id: "late", log_type: "log", message: "written before SUBSCRIBED" });
    await act(async () => realtime.status!("SUBSCRIBED"));

    await waitFor(() =>
      expect(result.current.logs.at(-1)?.msg).toBe("written before SUBSCRIBED")
    );
    expect(result.current.logs).toHaveLength(1 + 1001); // "Connecting..." + history
    expect(result.current.systemHealth.tokensUsed).toBe(7);
  });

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
