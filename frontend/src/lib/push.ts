import { api, ApiError } from "@/lib/api";

/** Why this browser can or can't show alerts while the app is closed. */
export type PushSupport = "ready" | "insecure" | "install-first" | "blocked" | "unsupported";

/** iPads say that they're Macs, but no Mac has a touch screen. */
const isIPad = (agent: string, touchPoints: number) => /iPad/.test(agent) || (/Macintosh/.test(agent) && touchPoints > 1);

export function pushSupport(): PushSupport {
  if (!window.isSecureContext) return "insecure";
  const { userAgent, maxTouchPoints } = navigator;
  const isApple = /iPhone|iPod/.test(userAgent) || isIPad(userAgent, maxTouchPoints);
  if (isApple && !(navigator as { standalone?: boolean }).standalone) return "install-first";
  if (!("serviceWorker" in navigator) || !window.PushManager || !window.Notification) return "unsupported";
  return Notification.permission === "denied" ? "blocked" : "ready";
}

// The first that matches. Most browsers also claim to be Chrome, and Chrome claims to be Safari.
const BROWSERS: [RegExp, string][] = [
  [/SamsungBrowser/, "Samsung Internet"],
  [/Edg/, "Edge"],
  [/OPR/, "Opera"],
  [/Firefox|FxiOS/, "Firefox"],
  [/Chrome|CriOS/, "Chrome"],
  [/AppleWebKit/, "Safari"],
];
const SYSTEMS: [RegExp, string][] = [
  [/Android/, "Android"],
  [/iPhone|iPod/, "iPhone"],
  [/Windows/, "Windows"],
  [/CrOS/, "ChromeOS"],
  [/Macintosh/, "Mac"],
  [/Linux/, "Linux"],
];

/** Such as "Chrome on Android", to tell devices apart. */
export function deviceName(agent: string, touchPoints: number): string {
  const find = (list: [RegExp, string][]) => list.find(([pattern]) => pattern.test(agent))?.[1];
  const browser = find(BROWSERS) ?? "A browser";
  const system = isIPad(agent, touchPoints) ? "iPad" : find(SYSTEMS);
  return system ? `${browser} on ${system}` : browser;
}

// Which subscription the server was told about. It isn't told again each time the app opens, or a
// device that was removed on another one would come back.
const SENT = "megoo-alerts-sent";

/** After signing in, because signing out removed this device from the server. */
export function forgetWhatWasSent() {
  localStorage.removeItem(SENT);
}

async function send(subscription: PushSubscription) {
  const { endpoint, keys } = subscription.toJSON();
  const name = deviceName(navigator.userAgent, navigator.maxTouchPoints);
  await api("/api/push/devices", { method: "POST", body: { endpoint, p256dh: keys?.p256dh, auth: keys?.auth, name } });
  localStorage.setItem(SENT, endpoint!);
}

/** Tells the server about this device if it has alerts turned on and the server may not know. */
export async function sendAgain() {
  try {
    const registration = await navigator.serviceWorker?.getRegistration();
    const subscription = await registration?.pushManager?.getSubscription();
    if (subscription && subscription.toJSON().endpoint !== localStorage.getItem(SENT)) await send(subscription);
  } catch {
    // The next time the app opens will do.
  }
}

/** Call it when the user taps, or the browser doesn't ask for permission. */
export async function turnOn() {
  const permission = await Notification.requestPermission();
  if (permission === "denied") return; // pushSupport() says "blocked" from now on
  if (permission !== "granted") {
    throw new ApiError(0, "not_allowed", "Alerts need your permission. Try again, and choose “Allow” when the browser asks.");
  }
  const { key } = await api<{ key: string }>("/api/push/key");
  let subscription: PushSubscription;
  try {
    await navigator.serviceWorker.register("/sw.js", { updateViaCache: "none" });
    const { pushManager } = await navigator.serviceWorker.ready;
    // An old one may not work any more, or belong to an earlier installation of the app.
    await (await pushManager.getSubscription())?.unsubscribe();
    subscription = await pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: key });
  } catch {
    throw new ApiError(0, "not_subscribed", "This browser couldn't be reached for alerts. Some browsers have a setting for push messages that has to be on.");
  }
  await send(subscription);
}

/** For this device, after it was removed from the server. */
export async function turnOff() {
  forgetWhatWasSent();
  const registration = await navigator.serviceWorker?.getRegistration();
  await (await registration?.pushManager?.getSubscription())?.unsubscribe().catch(() => {});
}
