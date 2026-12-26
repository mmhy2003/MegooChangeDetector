import { afterEach, expect, test, vi } from "vitest";

import { api, ApiError } from "@/lib/api";
import { leaveFor } from "@/lib/leave";

vi.mock("@/lib/leave", () => ({ leaveFor: vi.fn() }));

function answer(status: number, body?: unknown) {
  const text = body === undefined ? null : typeof body === "string" ? body : JSON.stringify(body);
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(text, { status })));
}

afterEach(() => vi.unstubAllGlobals());

test("gives the answer", async () => {
  answer(200, { timezone: "UTC" });
  expect(await api("/api/account")).toEqual({ timezone: "UTC" });
});

test("sends a body as JSON", async () => {
  answer(204);
  expect(await api("/api/account/sign-in", { method: "POST", body: { password: "x" } })).toBeUndefined();
  expect(fetch).toHaveBeenCalledWith("/api/account/sign-in", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: '{"password":"x"}',
  });
});

test("passes on the server's message", async () => {
  answer(401, { detail: { code: "wrong_password", message: "That password isn't right." } });
  const error = await api("/x").catch((e) => e);
  expect(error).toBeInstanceOf(ApiError);
  expect(error).toMatchObject({ status: 401, code: "wrong_password", message: "That password isn't right." });
  expect(leaveFor).not.toHaveBeenCalled();
});

test("being signed out leads to sign-in and back", async () => {
  window.history.pushState({}, "", "/settings?a=1");
  answer(401, { detail: { code: "signed_out", message: "…" } });
  await api("/x").catch(() => {});
  expect(leaveFor).toHaveBeenCalledWith("/sign-in?next=%2Fsettings%3Fa%3D1");
});

test("an answer from the proxy instead of the API is explained", async () => {
  answer(502, "<html>Bad gateway</html>");
  await expect(api("/x")).rejects.toThrow("The server isn't answering. Try again in a moment.");
});

test("having no connection is explained", async () => {
  vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
  await expect(api("/x")).rejects.toThrow("Can't reach the server. Check your connection and try again.");
});
