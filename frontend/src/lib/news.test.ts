import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { listenForNews } from "@/lib/news";

class Source {
  static last: Source;
  onopen?: () => void;
  constructor(readonly url: string) {
    Source.last = this;
  }
  close() {}
}

beforeEach(() => vi.stubGlobal("EventSource", Source));
afterEach(() => vi.unstubAllGlobals());

test("connecting counts as news, because something can have happened since the page was made", () => {
  const listener = vi.fn();
  const stop = listenForNews(listener);
  expect(listener).not.toHaveBeenCalled();
  Source.last.onopen!();
  expect(listener).toHaveBeenCalledWith({ kind: "everything", id: null });
  stop();
});
