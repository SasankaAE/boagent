export type Profile = {
  id: string;
  email: string;
  display_name: string;
  timezone: string;
  currency_code: "LKR" | "USD" | null;
  savings_target_percent: number;
  plan: string;
  currency_locked: boolean;
};

export function apiUrl(path: string): string {
  const base = process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000";
  return `${base}${path}`;
}

export function profileRequest(path: string, token: string, body?: unknown): Request {
  const headers = new Headers();
  headers.set("Authorization", `Bearer ${token}`);
  headers.set("Accept", "application/json");
  if (body !== undefined) {
    headers.set("Content-Type", "application/json");
  }
  return new Request(apiUrl(path), {
    method: body === undefined ? "GET" : "PATCH",
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  });
}

export class ApiRequestError extends Error {
  readonly code: string;

  constructor(code: string, message: string) {
    super(`${code}: ${message}`);
    this.name = "ApiRequestError";
    this.code = code;
  }
}

export function isAccountDeleted(error: unknown): boolean {
  return error instanceof ApiRequestError && error.code === "account_deleted";
}

export async function readProfile(token: string): Promise<Profile> {
  const response = await fetch(profileRequest("/api/v1/me", token));
  return parseProfile(response);
}

export async function updateProfile(token: string, body: unknown): Promise<Profile> {
  const response = await fetch(profileRequest("/api/v1/me", token, body));
  return parseProfile(response);
}

async function parseProfile(response: Response): Promise<Profile> {
  const payload: unknown = await response.json();
  if (!response.ok) {
    const code =
      typeof payload === "object" && payload !== null && "code" in payload
        ? String(payload.code)
        : "request_failed";
    const message =
      typeof payload === "object" && payload !== null && "message" in payload
        ? String(payload.message)
        : "Request failed.";
    throw new ApiRequestError(code, message);
  }
  return payload as Profile;
}
