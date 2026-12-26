import { expect, test } from "@playwright/test";

import { reset, setupCode } from "./database.ts";
import { SIGNED_IN } from "../sizes.ts";

test("create the account that the screen tests share", async ({ request }) => {
  await reset();
  const data = { code: setupCode(), password: "correct horse battery", timezone: "Europe/Paris" };
  expect((await request.post("/api/account/setup", { data })).status()).toBe(201);
  await request.storageState({ path: SIGNED_IN });
});
