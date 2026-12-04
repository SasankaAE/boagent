import { describe, expect, it } from "vitest";

import { ApiRequestError, isAccountDeleted, profileRequest } from "./api";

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

  it("treats a deleted account as a deletion that can be finished again", () => {
    const error = new ApiRequestError("account_deleted", "This account was deleted.");
    expect(isAccountDeleted(error)).toBe(true);
    expect(isAccountDeleted(new ApiRequestError("deletion_unavailable", "Account deletion is not available."))).toBe(false);
    expect(isAccountDeleted(new Error("account_deleted: This account was deleted."))).toBe(false);
  });
});
