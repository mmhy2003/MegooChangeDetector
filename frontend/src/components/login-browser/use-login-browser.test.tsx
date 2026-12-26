import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { useLoginBrowser } from "@/components/login-browser/use-login-browser";
import { api } from "@/lib/api";

vi.mock("@/lib/api", async (original) => ({ ...(await original<object>()), api: vi.fn() }));

class Socket {
  static all: Socket[] = [];
  static OPEN = 1;
  readyState = 0;
  sent: string[] = [];
  onopen?: () => void;
  onmessage?: (event: { data: unknown }) => void;
  onclose?: (event: { code: number }) => void;
  constructor() {
    // The API lets only the newest screen in, and tells the one before.
    const before = Socket.all.at(-1);
    Socket.all.push(this);
    if (before && before.readyState < 2) before.drop(4001);
  }
  send(text: string) {
    this.sent.push(text);
  }
  close() {
    this.readyState = 2;
  }
  drop(code: number) {
    this.readyState = 3;
    this.onclose?.({ code });
  }
}

const settings = { onFocus: () => {} };

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  Socket.all = [];
  vi.stubGlobal("WebSocket", Socket);
  vi.mocked(api).mockReset().mockResolvedValue(undefined);
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

test("coming back while it's connecting again doesn't take the screen away from itself", async () => {
  const { result } = renderHook(() => useLoginBrowser("1", settings));
  await waitFor(() => expect(Socket.all).toHaveLength(1));
  const answers: (() => void)[] = [];
  vi.mocked(api).mockImplementation(() => new Promise<void>((resolve) => answers.push(resolve)));
  await act(async () => {
    Socket.all[0].drop(1006); // the phone was locked
    await vi.advanceTimersByTimeAsync(1100); // it's connecting again
    document.dispatchEvent(new Event("visibilitychange")); // and now the user is back
    answers.splice(0).forEach((answer) => answer());
    await vi.advanceTimersByTimeAsync(3000);
  });
  expect(Socket.all).toHaveLength(2);
  expect(result.current.phase.name).not.toBe("ended");
});

test("another window takes over", async () => {
  const { result } = renderHook(() => useLoginBrowser("1", settings));
  await waitFor(() => expect(Socket.all).toHaveLength(1));
  await act(async () => Socket.all[0].drop(4001));
  expect(result.current.phase).toEqual({ name: "ended", message: "This sign-in is open in another window." });
});

test("a checker that doesn't answer is mentioned after a while", async () => {
  const { result } = renderHook(() => useLoginBrowser("1", settings));
  await waitFor(() => expect(Socket.all).toHaveLength(1));
  expect(result.current.slow).toBe(false);
  await act(() => vi.advanceTimersByTimeAsync(31_000));
  expect(result.current.slow).toBe(true);
});
