import { test } from "@playwright/test";

import { reset } from "./database.ts";

test("start without an account", reset);
