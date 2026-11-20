import { describe, expect, it } from "vitest";
import { recognitionApi } from "@src/shared/api/recognitionApi";

describe("recognition workbench contracts", () => {
it.each([[502, "连接未完成 · 重试"], [422, "模型输出未完成，未保存为成果或候选"]])("shows an actionable HTTP %s error without JSON syntax", async (status, message) => {
    await expect(recognitionApi.testSettings({ purpose: "generation", fetchImpl: async () => ({
      ok: false, status, text: async () => JSON.stringify({ detail: "model_output_incomplete" }),
    }) })).rejects.toThrow(message);
  });
it("uses the body-free source-policy read and CAS write contracts", async () => {
    const calls = [];
    const fetchImpl = async (url, init) => { calls.push({ url, init }); return { ok: true, status: 200, json: async () => ({ nodes: [] }) }; };
    await recognitionApi.loadSourcePolicy({ projectId: "project-a", sourceType: "experience", sourceId: "experience-1", revision: 2, fetchImpl });
    await recognitionApi.saveSourcePolicy({ projectId: "project-a", sourceType: "experience", sourceId: "experience-1", expectedSourceRevision: 2, expectedPolicyRevision: 4, allowedPurposes: ["generation", "embedding", "rerank"], fetchImpl });
    expect(calls[0].url).toBe("/api/recognition/source-policies/experience/experience-1?project_id=project-a&revision=2");
    expect(calls[1].url).toBe("/api/recognition/source-policies/experience/experience-1");
    expect(JSON.parse(calls[1].init.body)).toEqual({ project_id: "project-a", expected_source_revision: 2, expected_policy_revision: 4, allowed_purposes: ["generation", "embedding", "rerank"] });
  });
it("keeps every selected recognition revision when proposing a merge", async () => {
    let payload;
    await recognitionApi.mergeRecognitions({
      projectId: "project-a", expectedRevisions: { "recognition-1": 2, "recognition-2": 5 },
      content: "合并后的认识", conditions: "当前本地阶段",
      fetchImpl: async (_url, init) => {
        payload = JSON.parse(init.body);
        return { ok: true, status: 200, json: async () => ({}) };
      },
    });
    expect(payload).toMatchObject({ project_id: "project-a", expected_revisions: { "recognition-1": 2, "recognition-2": 5 }, conditions: "当前本地阶段" });
  });
});
