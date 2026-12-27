import { createDecipheriv, createECDH, hkdfSync, randomBytes } from "node:crypto";
import { expect, type Page } from "@playwright/test";

const SITE = "http://testsite:8000";

export type Arrived = { id: string; title: string; body: string; path: string };

/** Test browsers can't subscribe with a real push service, so this one has keys that we made. */
export class Phone {
  readonly id = randomBytes(8).toString("hex");
  private keys = createECDH("prime256v1");
  private auth = randomBytes(16);

  private constructor() {
    this.keys.generateKeys();
  }

  /** Call before opening a page. */
  static async in(page: Page): Promise<Phone> {
    const phone = new Phone();
    await page.context().grantPermissions(["notifications"], { origin: "http://localhost" });
    const device = {
      endpoint: `${SITE}/push/${phone.id}`,
      keys: { p256dh: phone.keys.getPublicKey().toString("base64url"), auth: phone.auth.toString("base64url") },
    };
    await page.addInitScript((device) => {
      if (!("PushManager" in window)) return;
      const subscription = {
        endpoint: device.endpoint,
        toJSON: () => device,
        unsubscribe: async () => (localStorage.removeItem("test-subscribed"), true),
      };
      PushManager.prototype.subscribe = async function (options) {
        if (!options?.userVisibleOnly || !options.applicationServerKey) throw new Error("Chrome wouldn't allow this");
        localStorage.setItem("test-subscribed", "1");
        return subscription as unknown as PushSubscription;
      };
      PushManager.prototype.getSubscription = async () =>
        localStorage.getItem("test-subscribed") ? (subscription as unknown as PushSubscription) : null;
    }, device);
    return phone;
  }

  async messages(): Promise<string[]> {
    const all: { body: string }[] = await (await fetch(`${SITE}/control/push/${this.id}`)).json();
    return all.map(({ body }) => this.decrypt(Buffer.from(body, "base64")));
  }

  async answers(status: number) {
    await control("push", { id: this.id, status });
  }

  /** The way it's described in RFC 8291 and RFC 8188. */
  private decrypt(message: Buffer): string {
    const salt = message.subarray(0, 16);
    const sender = message.subarray(21, 21 + message[20]);
    const encrypted = message.subarray(21 + message[20]);
    const about = Buffer.concat([Buffer.from("WebPush: info\0"), this.keys.getPublicKey(), sender]);
    const secret = Buffer.from(hkdfSync("sha256", this.keys.computeSecret(sender), this.auth, about, 32));
    const derive = (what: string, length: number) =>
      Buffer.from(hkdfSync("sha256", secret, salt, `Content-Encoding: ${what}\0`, length));
    const cipher = createDecipheriv("aes-128-gcm", derive("aes128gcm", 16), derive("nonce", 12));
    cipher.setAuthTag(encrypted.subarray(-16));
    const text = Buffer.concat([cipher.update(encrypted.subarray(0, -16)), cipher.final()]);
    return text.subarray(0, text.lastIndexOf(2)).toString();
  }

  /** Waits for a message, and hands it to the service worker like a push service would. */
  async receives(page: Page, number = 1): Promise<Arrived> {
    await expect.poll(async () => (await this.messages()).length, { timeout: 40_000 }).toBeGreaterThanOrEqual(number);
    const data = (await this.messages())[number - 1];
    await deliver(page, data);
    return JSON.parse(data);
  }
}

export async function deliver(page: Page, data: string) {
  await page.evaluate(() => navigator.serviceWorker.ready);
  const devtools = await page.context().newCDPSession(page);
  const registered = new Promise<string>((resolve) =>
    devtools.on("ServiceWorker.workerRegistrationUpdated", ({ registrations }) => {
      const ours = registrations.find((r) => r.scopeURL === "http://localhost/" && !r.isDeleted);
      if (ours) resolve(ours.registrationId);
    }),
  );
  await devtools.send("ServiceWorker.enable");
  await devtools.send("ServiceWorker.deliverPushMessage", { origin: "http://localhost", registrationId: await registered, data });
  await devtools.detach();
  // Whoever asks Chrome for the notifications in the moment in which one is being shown makes it disappear.
  // The app never asks, but these tests do.
  await page.waitForTimeout(300);
}

export const notifications = (page: Page) =>
  page.evaluate(async () => {
    const shown = await (await navigator.serviceWorker.ready).getNotifications();
    return shown.map(({ title, body, tag, icon, badge }) => ({ title, body, tag, icon, badge }));
  });

/** Taps on the notification that's shown. */
export async function tapNotification(page: Page) {
  const worker = page.context().serviceWorkers()[0] ?? (await page.context().waitForEvent("serviceworker"));
  await worker.evaluate(async () => {
    const scope = self as unknown as { registration: ServiceWorkerRegistration; dispatchEvent(event: Event): void };
    const [notification] = await scope.registration.getNotifications();
    const Tapped = (self as unknown as { NotificationEvent: new (type: string, init: object) => Event }).NotificationEvent;
    scope.dispatchEvent(new Tapped("notificationclick", { notification }));
  });
}

export async function control(what: "push" | "telegram" | "reset", body: object = {}) {
  const response = await fetch(`${SITE}/control/${what}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  expect(response.status).toBe(204);
}

// Telegram. See testsite/testsite/telegram.py

export const TOKEN = "123456:only-for-tests-abcdefghijklmnopqrs";
const ME = { id: 5_000_000_001, first_name: "Sam", username: "samlee" };
const CHAT = { id: ME.id, type: "private" };

export const write = (text: string) => control("telegram", { updates: [{ message: { message_id: 1, chat: CHAT, from: ME, text } }] });

export const tap = (data: string) =>
  control("telegram", { updates: [{ callback_query: { id: "1", from: ME, data, message: { message_id: 7, chat: CHAT } } }] });

type Call = {
  method: string;
  chat_id?: number;
  text?: string;
  reply_markup?: { inline_keyboard: { text: string; url?: string; callback_data?: string }[][] };
};

export const calls = async (method: string): Promise<Call[]> =>
  ((await (await fetch(`${SITE}/control/telegram`)).json()) as Call[]).filter((call) => call.method === method);

/** Connects the bot without going through the screen. */
export async function connectTelegram(page: Page) {
  const { link } = await (await page.request.put("/api/telegram", { data: { token: TOKEN } })).json();
  await write(`/start ${new URL(link).searchParams.get("start")}`);
  await expect.poll(async () => (await (await page.request.get("/api/telegram")).json()).state, { timeout: 15_000 }).toBe("asking");
  expect((await page.request.post("/api/telegram/confirm", { data: { yes: true } })).status()).toBe(204);
}
