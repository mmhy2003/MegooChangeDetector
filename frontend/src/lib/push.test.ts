import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { api } from "@/lib/api";
import { deviceName, forgetWhatWasSent, pushSupport, sendAgain } from "@/lib/push";

vi.mock("@/lib/api", async (original) => ({ ...(await original<object>()), api: vi.fn() }));

const IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.5 Mobile/15E148 Safari/604.1";
const MAC = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.5 Safari/605.1.15";
const ANDROID = "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Mobile Safari/537.36";
const WINDOWS = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36";

function browser(settings: { secure?: boolean; agent?: string; touch?: number; standalone?: boolean; permission?: string; push?: boolean } = {}) {
  const { secure = true, agent = ANDROID, touch = 0, standalone = false, permission = "default", push = true } = settings;
  vi.stubGlobal("isSecureContext", secure);
  vi.stubGlobal("navigator", { userAgent: agent, maxTouchPoints: touch, standalone, ...(push && { serviceWorker: {} }) });
  vi.stubGlobal("PushManager", push ? class {} : undefined);
  vi.stubGlobal("Notification", push ? { permission } : undefined);
}

beforeEach(() => {
  localStorage.clear();
  vi.mocked(api).mockReset();
});
afterEach(() => vi.unstubAllGlobals());

test.each([
  ["ready", {}],
  ["ready", { permission: "granted" }],
  ["blocked", { permission: "denied" }],
  ["insecure", { secure: false, push: false }],
  ["insecure", { secure: false, push: false, agent: IPHONE }],
  ["unsupported", { push: false }],
  ["install-first", { agent: IPHONE, push: false }],
  ["install-first", { agent: MAC, touch: 5, push: false }], // an iPad says it's a Mac
  ["ready", { agent: IPHONE, standalone: true }],
  ["unsupported", { agent: IPHONE, standalone: true, push: false }], // an old iPhone
  ["ready", { agent: MAC }],
])("%s: %j", (expected, settings) => {
  browser(settings);
  expect(pushSupport()).toBe(expected);
});

test.each([
  [ANDROID, 5, "Chrome on Android"],
  [WINDOWS, 0, "Chrome on Windows"],
  [`${WINDOWS} Edg/140.0.0.0`, 0, "Edge on Windows"],
  [`${ANDROID} OPR/90.0`, 5, "Opera on Android"],
  [ANDROID.replace("Chrome/", "SamsungBrowser/28.0 Chrome/"), 5, "Samsung Internet on Android"],
  [IPHONE, 5, "Safari on iPhone"],
  [IPHONE.replace(/Version.*/, "Mobile/15E148"), 5, "Safari on iPhone"], // installed
  [IPHONE.replace("Version/18.5", "CriOS/140.0"), 5, "Chrome on iPhone"],
  [MAC, 0, "Safari on Mac"],
  [MAC, 5, "Safari on iPad"],
  ["Mozilla/5.0 (X11; Linux x86_64; rv:143.0) Gecko/20100101 Firefox/143.0", 0, "Firefox on Linux"],
  ["Mozilla/5.0 (X11; CrOS x86_64 14541.0.0) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36", 0, "Chrome on ChromeOS"],
  ["", 0, "A browser"],
])("%s with %i fingers is called %s", (agent, touch, name) => {
  expect(deviceName(agent, touch)).toBe(name);
});

/** A browser that has a subscription. */
function subscribed(endpoint: string | null) {
  browser({ permission: "granted" });
  const subscription = endpoint && { toJSON: () => ({ endpoint, keys: { p256dh: "p", auth: "a" } }) };
  const registration = { pushManager: { getSubscription: async () => subscription } };
  vi.stubGlobal("navigator", { ...navigator, serviceWorker: { getRegistration: async () => registration } });
}

test("opening the app sends the subscription once, and again after signing in again", async () => {
  subscribed("https://push.example/1");
  await sendAgain();
  await sendAgain();
  expect(api).toHaveBeenCalledTimes(1);
  expect(api).toHaveBeenCalledWith("/api/push/devices", {
    method: "POST",
    body: { endpoint: "https://push.example/1", p256dh: "p", auth: "a", name: "Chrome on Android" },
  });
  forgetWhatWasSent();
  await sendAgain();
  expect(api).toHaveBeenCalledTimes(2);
  subscribed("https://push.example/2"); // the browser replaced it
  await sendAgain();
  expect(api).toHaveBeenCalledTimes(3);
});

test("what couldn't be sent is sent the next time", async () => {
  subscribed("https://push.example/1");
  vi.mocked(api).mockRejectedValueOnce(new Error());
  await sendAgain();
  await sendAgain();
  expect(api).toHaveBeenCalledTimes(2);
});

test("nothing is sent without a subscription, or where there are no service workers", async () => {
  subscribed(null);
  await sendAgain();
  browser({ secure: false, push: false });
  await sendAgain();
  expect(api).not.toHaveBeenCalled();
});
