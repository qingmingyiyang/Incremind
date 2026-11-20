import { describe, expect, it, vi } from "vitest";
import { confirmRestoreSafetyGate, createMemorySnapshot, createRollbackPlan, listMemorySnapshots } from "@src/features/settings/localMemoryVaultApi";

describe("localMemoryVaultApi", () => {
it("listMemorySnapshots calls snapshots endpoint", async () => {
    const fetchImpl = vi.fn(() =>
      Promise.resolve({ ok: true, status: 200, json: async () => ({ snapshots: [{ snapshot_id: "snap-001" }] }) }),
    );
    const result = await listMemorySnapshots({ fetchImpl });
    expect(result.snapshots).toHaveLength(1);
  });
it("createMemorySnapshot posts label and notes", async () => {
    const fetchImpl = vi.fn(() => Promise.resolve({
      ok: true, status: 200, json: async () => ({ snapshot_id: "snap-new" }),
    }));
    const result = await createMemorySnapshot({ label: "测试快照", notes: "备注", fetchImpl });
    expect(result.snapshot_id).toBe("snap-new");
    const body = JSON.parse(fetchImpl.mock.calls[0][1].body);
    expect(body.label).toBe("测试快照");
  });
it("createRollbackPlan posts to snapshot-specific endpoint", async () => {
    const fetchImpl = vi.fn(() => Promise.resolve({
      ok: true, status: 200, json: async () => ({
        rollback_id: "rb-1", target_snapshot_id: "snap-1", warning: "warning",
        layers_to_change: [], current_layer_counts: {}, target_layer_counts: {},
      }),
    }));
    const result = await createRollbackPlan({ snapshotId: "snap-1", fetchImpl });
    expect(result.rollback_id).toBe("rb-1");
    expect(fetchImpl.mock.calls[0][0]).toContain("/snap-1/rollback-plan");
  });
it("createRollbackPlan rejects empty snapshotId", async () => {
    await expect(createRollbackPlan({ snapshotId: "", fetchImpl: vi.fn() })).rejects.toThrow(
      "snapshotId is required",
    );
  });
it("confirmRestoreSafetyGate posts to snapshot rollback endpoint", async () => {
    const fetchImpl = vi.fn(() => Promise.resolve({
      ok: true, status: 200, json: async () => ({ status: "blocked_pre_restore_only", restore_executed: false }),
    }));
    const result = await confirmRestoreSafetyGate({ snapshotId: "snap-1", rollbackId: "rb-1", fetchImpl });
    expect(result.restore_executed).toBe(false);
    expect(fetchImpl.mock.calls[0][0]).toContain("/snap-1/rollback");
    expect(JSON.parse(fetchImpl.mock.calls[0][1].body)).toMatchObject({ rollback_id: "rb-1", confirm: true });
  });
it("confirmRestoreSafetyGate rejects missing rollbackId", async () => {
    await expect(
      confirmRestoreSafetyGate({ snapshotId: "snap-1", rollbackId: "", fetchImpl: vi.fn() }),
    ).rejects.toThrow("rollbackId is required");
  });
it("fails explicitly when endpoint is unavailable", async () => {
    const fetchImpl = vi.fn(() => Promise.resolve({ ok: false, status: 503 }));
    await expect(listMemorySnapshots({ fetchImpl })).rejects.toThrow("503");
  });
});
