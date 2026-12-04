import { describe, expect, it } from "vitest";

import { profileRequest } from "./api";

describe("profileRequest", () => {
  it("sends the access token and does not send user_id", async () => {
    const request = profileRequest("/api/v1/me", "access-token", {
      display_name: "Asha",
    });
    expect(request.headers.get("Authorization")).toBe("Bearer access-token");
    expect(request.headers.get("x-user-id")).toBeNull();
    const body = await request.json();
    expect(body).toEqual({ display_name: "Asha" });
    expect(body.user_id).toBeUndefined();
    expect(request.url).toContain("/api/v1/me");
  });
});
