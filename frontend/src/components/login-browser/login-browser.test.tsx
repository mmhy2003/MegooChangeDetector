import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { LoginBrowser } from "@/components/login-browser/login-browser";

vi.mock("@/lib/api", async (original) => ({ ...(await original<object>()), api: vi.fn().mockResolvedValue(undefined) }));

class Socket {
  static last: Socket;
  static OPEN = 1;
  readyState = 1;
  sent: { t: string }[] = [];
  onmessage?: (event: { data: unknown }) => void;
  constructor() {
    Socket.last = this;
  }
  send(text: string) {
    this.sent.push(JSON.parse(text));
  }
  close() {}
}

const says = (message: object) => act(async () => Socket.last.onmessage!({ data: JSON.stringify(message) }));
const shows = () => act(async () => Socket.last.onmessage!({ data: new Blob(["picture"]) }));
const field = () => screen.getByLabelText("Type into the site");

beforeEach(async () => {
  vi.stubGlobal("WebSocket", Socket);
  vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} });
  URL.createObjectURL = vi.fn(() => `blob:${Math.random()}`);
  URL.revokeObjectURL = vi.fn();
  Socket.last = undefined as unknown as Socket;
  render(<LoginBrowser login={{ id: "1", name: "Shop" }} onSaved={() => {}} onClose={() => {}} />);
  await waitFor(() => expect(Socket.last).toBeDefined());
  await shows();
});
afterEach(() => vi.unstubAllGlobals());

test("it stays a password field while new pictures come", async () => {
  // Otherwise the phone's keyboard may learn the password.
  await says({ t: "focus", editable: true, secret: true, tapped: true });
  expect(field()).toHaveAttribute("type", "password");
  await shows();
  await says({ t: "page", url: "https://x.com/login" });
  expect(field()).toHaveAttribute("type", "password");
  await says({ t: "focus", editable: true, secret: false, tapped: true });
  expect(field()).toHaveAttribute("type", "text");
});

test("after Enter it's a password field until the site has said what's next", async () => {
  await says({ t: "focus", editable: true, secret: false, tapped: true });
  field().focus();
  await userEvent.keyboard("{Enter}");
  expect(Socket.last.sent).toContainEqual({ t: "key", k: "Enter" });
  await shows();
  expect(field()).toHaveAttribute("type", "password");
});

test("typing goes to the site, and Escape gets out", async () => {
  await userEvent.click(screen.getByRole("button", { name: /^The site/ }));
  expect(field()).toHaveFocus();
  await userEvent.keyboard("ab{Backspace}{Tab}");
  expect(Socket.last.sent.filter(({ t }) => t === "text" || t === "key")).toEqual([
    { t: "text", s: "a" },
    { t: "text", s: "b" },
    { t: "key", k: "Backspace" },
    { t: "key", k: "Tab" },
  ]);
  await userEvent.keyboard("{Escape}");
  expect(screen.getByRole("button", { name: /^The site/ })).toHaveFocus();
});

test("a tap lands on what the user sees, also while the picture is stretched", async () => {
  // The area has just grown from 400 to 500 px, and the picture is still the one from before.
  const site = screen.getByRole("button", { name: /^The site/ });
  const image = site.querySelector("img")!;
  Object.defineProperties(image, { naturalWidth: { value: 560 }, naturalHeight: { value: 800 } }); // twice the pixels
  site.getBoundingClientRect = () => ({ left: 10, top: 100, width: 280, height: 500 }) as DOMRect;
  fireEvent.click(site, { clientX: 150, clientY: 350, detail: 1 });
  expect(Socket.last.sent).toContainEqual({ t: "tap", x: 140, y: 200 });
});
