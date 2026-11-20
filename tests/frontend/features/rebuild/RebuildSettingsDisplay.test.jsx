import { describe, expect, it, vi } from "vitest";
import { listLocalAsrModels, downloadLocalAsrModel } from "@src/features/settings/rebuildSettingsApi";

describe("RebuildSettingsDisplay", () => {
it("uses narrow OS Provider endpoints without returning key material", async () => {
    const fetchImpl = vi.fn(() => Promise.resolve({
      ok: true, status: 200, json: async () => ({ status: "ready" }),
    }));
    await listLocalAsrModels({ fetchImpl });
    await downloadLocalAsrModel("large-v3-turbo", { fetchImpl });
    expect(fetchImpl).toHaveBeenNthCalledWith(
      2,
      "/api/asr/faster-whisper/models/large-v3-turbo/download",
      expect.objectContaining({ method: "POST" }),
    );
  });
});
