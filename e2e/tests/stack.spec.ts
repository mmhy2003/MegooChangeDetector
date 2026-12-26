import { expect, test } from "@playwright/test";

test("one address serves the app and the API", async ({ request }) => {
  const page = await request.get("/");
  expect(page.headers()["content-type"]).toContain("text/html");
  const health = await request.get("/api/health");
  expect(await health.json()).toEqual({ status: "ok" });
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
