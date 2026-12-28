// Lets the app open without a connection, to say that there is none.
// It stores only that one page. Pages and answers from the API can be private, so they're never kept.
const CACHE = "offline-1"; // change the number when offline.html changes
const OFFLINE = "/offline.html";

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(CACHE).then((cache) => cache.add(new Request(OFFLINE, { cache: "reload" }))));
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((names) => Promise.all(names.filter((name) => name !== CACHE).map((name) => caches.delete(name))))
      .then(() => self.clients.claim()),
  );
});

self.addEventListener("fetch", (event) => {
  if (event.request.mode !== "navigate") return;
  event.respondWith(fetch(event.request).catch(() => caches.match(OFFLINE)));
});

// Alerts. backend/app/alerts/push.py sends them.

self.addEventListener("push", (event) => event.waitUntil(show(event.data)));

/** Always shows something: Apple takes the permission away from apps that don't. */
async function show(data) {
  let alert = {};
  try {
    alert = data.json();
  } catch {
    // Then it's just a hint that something is new.
  }
  await self.registration.showNotification(alert.title || "Change Detector", {
    body: alert.body || "Something is new. Open the app to see it.",
    tag: alert.id || "", // the same alert again replaces the first
    icon: "/icons/icon-192.png",
    badge: "/icons/badge-96.png",
    data: { path: alert.path || "/" },
  });
}

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  event.waitUntil(open(new URL(event.notification.data?.path || "/", self.location.origin)));
});

async function open(address) {
  if (address.origin !== self.location.origin) return;
  const windows = await self.clients.matchAll({ type: "window" });
  // Not in a window with a form, which would lose what was typed.
  const free = windows.find((window) => !/\/(new|edit)$/.test(new URL(window.url).pathname));
  try {
    if (!free) throw new Error("No window to use");
    await free.focus().catch(() => {});
    await free.navigate(address.href);
  } catch {
    await self.clients.openWindow(address.href).catch(() => {});
  }
}

// Browsers may replace a subscription at any time.
self.addEventListener("pushsubscriptionchange", (event) => event.waitUntil(renew(event)));

async function renew(event) {
  const answer = await fetch("/api/push/devices");
  const devices = answer.ok ? await answer.json() : [];
  const known = devices.find((device) => device.this_one);
  if (!known) return; // turned off, or signed out
  const { key } = await (await fetch("/api/push/key")).json();
  const subscription =
    event.newSubscription ??
    (await self.registration.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: key }));
  const { endpoint, keys } = subscription.toJSON();
  await fetch("/api/push/devices", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ endpoint, ...keys, name: known.name }),
  });
  // With a new address it's a new device. The old one is only in the way then.
  const now = await (await fetch("/api/push/devices")).json();
  if (now.some((device) => device.this_one && device.id !== known.id)) {
    await fetch(`/api/push/devices/${known.id}`, { method: "DELETE" });
  }
}
