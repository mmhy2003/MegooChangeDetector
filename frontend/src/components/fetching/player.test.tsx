import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, test, vi } from "vitest";

import { Player, Players } from "@/components/fetching/player";
import { api, ApiError } from "@/lib/api";

vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh: () => {} }) }));
vi.mock("@/lib/api", async (original) => ({ ...(await original<typeof import("@/lib/api")>()), api: vi.fn() }));
const asked = vi.mocked(api);
const EXPIRED = "This video can't be played. Its address may have expired.";

const load = vi.spyOn(HTMLMediaElement.prototype, "load").mockImplementation(() => {});
const pause = vi.spyOn(HTMLMediaElement.prototype, "pause").mockImplementation(() => {});

beforeEach(() => {
  asked.mockReset().mockResolvedValue(undefined);
  load.mockClear();
  pause.mockClear();
});

const page = (paused = false, checked = "10:00") => (
    <Players>
      <section aria-label="one">
        <Player id="a" name="Latest video" type="video" watch="w" paused={paused} checked={checked} />
      </section>
      <section aria-label="two">
        <Player id="b" name="Tune" type="sound" watch="w" paused={paused} checked={checked} />
      </section>
    </Players>
);
const show = (paused = false) => render(page(paused));
const media = (name: string) => screen.queryByLabelText(name, { selector: "video, audio" }) as HTMLVideoElement | null;

test("nothing is loaded before the user wants to play it", async () => {
  show();
  expect(media("Latest video")).toBeNull();
  expect(asked).not.toHaveBeenCalled();
  await userEvent.click(screen.getByRole("button", { name: "Play Latest video" }));
  const [tried, options] = asked.mock.calls[0];
  expect([tried.split("?")[0], options?.method]).toEqual(["/api/media/a/try", "POST"]);
  const player = tried.split("?")[1];
  expect(player).toMatch(/^player=.{8,}$/);
  expect(media("Latest video")).toHaveAttribute("src", `/api/media/a?${player}`);
  expect(media("Latest video")).toHaveAttribute("controls");
  expect(media("Latest video")).toHaveFocus();
});

test("one at a time", async () => {
  show();
  await userEvent.click(screen.getByRole("button", { name: "Play Latest video" }));
  await userEvent.click(screen.getByRole("button", { name: "Play Tune" }));
  expect(media("Tune")?.tagName).toBe("AUDIO");
  expect(media("Latest video")).toBeNull();
  expect(screen.getByRole("button", { name: "Play Latest video" })).toBeVisible();
});

test("a browser goes on loading what has only left the page, so it's told to stop", async () => {
  const { unmount } = show();
  await userEvent.click(screen.getByRole("button", { name: "Play Latest video" }));
  const video = media("Latest video")!;
  expect(load).not.toHaveBeenCalled();
  await userEvent.click(screen.getByRole("button", { name: "Play Tune" }));
  expect([video.hasAttribute("src"), pause.mock.contexts, load.mock.contexts]).toEqual([false, [video], [video]]);
  const sound = media("Tune")!;
  unmount();
  expect([sound.hasAttribute("src"), load.mock.contexts]).toEqual([false, [video, sound]]);
});

test("the app knows them all as one player, so the next one ends the last", async () => {
  show();
  for (const name of ["Play Latest video", "Play Tune", "Play Latest video"]) await userEvent.click(screen.getByRole("button", { name }));
  expect(new Set(asked.mock.calls.map(([url]) => url.split("?")[1])).size).toBe(1);
});

test("what can't be played says so, and how to go on", async () => {
  asked.mockRejectedValueOnce(new ApiError(409, "not_playable", EXPIRED));
  show();
  await userEvent.click(screen.getByRole("button", { name: "Play Latest video" }));
  const one = within(screen.getByRole("region", { name: "one" }));
  expect(one.getByRole("alert")).toHaveTextContent(EXPIRED);
  await userEvent.click(one.getByRole("button", { name: "Check now" }));
  expect(asked.mock.lastCall).toEqual(["/api/watches/w/check", { method: "POST" }]);
  expect(one.queryByRole("alert")).toBeNull();
  expect(one.getByRole("button", { name: "Play Latest video" })).toBeVisible();
});

test("after another check, the problem is over", async () => {
  asked.mockRejectedValueOnce(new ApiError(409, "not_playable", EXPIRED));
  const { rerender } = show();
  await userEvent.click(screen.getByRole("button", { name: "Play Latest video" }));
  rerender(page(false, "10:00"));
  expect(screen.getByRole("alert")).toBeVisible();
  rerender(page(false, "11:00"));
  expect(screen.queryByRole("alert")).toBeNull();
});

test("a paused watch has to be resumed for that", async () => {
  asked.mockRejectedValueOnce(new ApiError(409, "not_playable", EXPIRED));
  show(true);
  await userEvent.click(screen.getByRole("button", { name: "Play Latest video" }));
  await userEvent.click(screen.getByRole("button", { name: "Resume" }));
  expect(asked.mock.lastCall![0]).toBe("/api/watches/w/resume");
});

test("too many have nothing to do with the address", async () => {
  asked.mockRejectedValueOnce(new ApiError(409, "busy", "Four are playing already. Close one first."));
  show();
  await userEvent.click(screen.getByRole("button", { name: "Play Latest video" }));
  expect(screen.getByRole("alert")).toHaveTextContent("Four are playing already.");
  expect(screen.queryByRole("button", { name: "Check now" })).toBeNull();
  expect(screen.getByRole("button", { name: "Play Latest video" })).toBeVisible();
});

test("a kind that the browser doesn't know", async () => {
  show();
  await userEvent.click(screen.getByRole("button", { name: "Play Latest video" }));
  const player = media("Latest video")!;
  Object.defineProperty(player, "error", { value: { code: 4 } });
  fireEvent.error(player);
  expect(screen.getByRole("alert")).toHaveTextContent("Your browser can't play this kind of video.");
  expect(screen.queryByRole("button", { name: "Check now" })).toBeNull();
});
