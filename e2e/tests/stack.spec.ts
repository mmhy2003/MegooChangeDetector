import { expect, test } from "@playwright/test";

test("one address serves the app and the API", async ({ request }) => {
  const page = await request.get("/");
  expect(page.headers()["content-type"]).toContain("text/html");
  const health = await request.get("/api/health");
  expect(await health.json()).toEqual({ status: "ok" });
});

test("guessing can't be hidden behind made-up addresses", async ({ request }) => {
  // These tests reach Caddy from 127.0.0.1, which it trusts like a proxy in front of it. Such a proxy
  // adds the visitor's real address (last) to whatever the visitor claimed (first).
  const guess = (claimed: string) =>
    request.post("http://127.0.0.1/api/account/sign-in", {
      data: { password: "not the password" },
      headers: { "X-Forwarded-For": `${claimed}, 203.0.113.9` },
    });
  const answers = [];
  for (let n = 1; n <= 7; n++) answers.push((await guess(`198.51.100.${n}`)).status());
  expect(answers).toEqual([401, 401, 401, 401, 401, 429, 429]);
});

test("a huge request is refused", async ({ request }) => {
  const data = { password: "x".repeat(2_000_000) };
  expect((await request.post("/api/account/sign-in", { data })).status()).toBe(413);
});

test("a page may only run its own scripts", async ({ request }) => {
  const policy = async () => (await request.get("/sign-in")).headers()["content-security-policy"];
  const first = await policy();
  expect(first).toMatch(/default-src 'self'; script-src 'self' 'nonce-[\w+/=]+' 'strict-dynamic';/);
  expect(first).toContain("frame-ancestors 'none'");
  expect(first).not.toContain("unsafe");
  expect(first).not.toContain("upgrade-insecure-requests"); // it would break the app over plain http
  expect(await policy()).not.toBe(first);
});

test("plain http doesn't ask browsers to insist on https", async ({ request }) => {
  expect((await request.get("/")).headers()).not.toHaveProperty("strict-transport-security");
});

test("an unknown API address is answered by the API", async ({ request }) => {
  const answer = await request.get("/api/nothing");
  expect(answer.status()).toBe(404);
  expect((await answer.json()).detail.code).toBe("not_found");
});

for (const address of ["/", "/api/health"]) {
  test(`security headers are set on ${address}`, async ({ request }) => {
    const headers = (await request.get(address)).headers();
    expect(headers).toMatchObject({
      "x-content-type-options": "nosniff",
      "x-frame-options": "DENY",
      "referrer-policy": "same-origin",
    });
    expect(headers).not.toHaveProperty("server");
    expect(headers).not.toHaveProperty("x-powered-by");
  });
}
