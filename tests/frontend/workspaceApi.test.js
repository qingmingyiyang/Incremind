import { afterEach, describe, expect, it, vi } from "vitest";
import { workspaceApi } from "@src/shared/api/workspaceApi";

afterEach(() => vi.unstubAllGlobals());

describe("workspace API", () => {
it("scopes list to a project", async () => {
    const fetch = vi.fn(async () => ({ ok: true, text: async () => '{"items":[]}' }));
    vi.stubGlobal("fetch", fetch);
    await workspaceApi.list("演示 项目");
    expect(fetch.mock.calls[0][0]).toContain("project_id=%E6%BC%94%E7%A4%BA+%E9%A1%B9%E7%9B%AE");
  });
it("scopes every item action to a non-default project", async () => {
    const fetch = vi.fn(async () => ({ ok: true, text: async () => '{}' }));
    vi.stubGlobal("fetch", fetch);
    const projectId = "private project";
    const controller = new AbortController();
    await workspaceApi.source(projectId, "item-1", { signal: controller.signal });
    await workspaceApi.retry(projectId, "item-1");
    for (const [url, options] of fetch.mock.calls) {
      if (url.includes("/source?")) expect(url).toContain("project_id=private+project");
      else expect(JSON.parse(options.body).project_id).toBe(projectId);
    }
    expect(fetch.mock.calls[0][1].signal).toBe(controller.signal);
  });
it("preserves structured request conflicts for retained item retries", async () => {
    const current = { id: "item-1", revision: 5, draft: { title: "服务器标题" } };
    const fetch = vi.fn(async () => ({ ok: false, status: 409, text: async () => JSON.stringify({ detail: { code: "draft_revision_conflict", current } }) }));
    vi.stubGlobal("fetch", fetch);
    await expect(workspaceApi.retry("demo", "item-1")).rejects.toMatchObject({ status: 409, code: "draft_revision_conflict", current });
  });
});
