import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useEffect, useState } from "react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { ValueItem, type EditedValue } from "@/components/fetching/value-item";
import type { Answer } from "@/lib/types";

const ANSWER: Answer = { g: [["avatar", "https://a.example/a.jpg?sig=1"], ["clip", "https://a.example/get?id=5"], ["city", "Paris"], ["n", { n: "5" }], ["list", { l: [], ids: [] }]] };
let sent: EditedValue;
const asked = vi.fn();

beforeEach(() => {
  URL.createObjectURL = () => "blob:picture";
  URL.revokeObjectURL = () => {};
  asked.mockReset().mockImplementation(async () => new Response(new Blob(["x"]), { status: 200 }));
  vi.stubGlobal("fetch", asked);
});
afterEach(() => vi.unstubAllGlobals());

function Item({ name, answer = ANSWER, ...more }: { name: string; answer?: Answer | null } & Partial<EditedValue>) {
  const [value, setValue] = useState<EditedValue>({ key: "1", name, path: [{ name }], new_by: null, text: "", address: null, picture_id: null, show_as: "text", may_disappear: false, rule: "changes", wanted: null, point: null, ...more });
  useEffect(() => void (sent = value));
  return <ValueItem form="f" answer={answer ?? undefined} lookId={answer ? "look" : undefined} value={value} onChange={(changed) => setValue({ ...value, ...changed })} onRemove={() => {}} />;
}

const rules = () => [...screen.getByLabelText("Tell me when").querySelectorAll("option")].map((option) => option.textContent);

test("only an address can be shown as something else", () => {
  for (const name of ["city", "n", "list"]) {
    const { unmount } = render(<Item name={name} />);
    expect(screen.queryByLabelText("Show as")).toBeNull();
    unmount();
  }
  render(<Item name="avatar" />);
  expect([...screen.getByLabelText("Show as").querySelectorAll("option")].map((option) => option.textContent)).toEqual(["Text", "Picture", "Video", "Sound"]);
});

test("a picture is shown, and has rules of its own", async () => {
  render(<Item name="avatar" />);
  await userEvent.selectOptions(screen.getByLabelText("Show as"), "Picture");
  expect(sent).toMatchObject({ show_as: "picture", rule: "replaced", wanted: null });
  expect(rules()).toEqual(["it's a different picture", "it disappears or comes back"]);
  expect(await screen.findByRole("img", { name: "avatar, as it is now" })).toHaveAttribute("src", "blob:picture");
  expect(asked.mock.calls[0][0]).toBe(`/api/fetches/look/picture?path=${encodeURIComponent('[{"name":"avatar"}]')}`);
  await userEvent.selectOptions(screen.getByLabelText("Show as"), "Text");
  expect(sent).toMatchObject({ show_as: "text", rule: "changes" });
  expect(screen.queryByRole("img")).toBeNull();
});

test("a picture that doesn't load says why", async () => {
  asked.mockImplementation(async () => new Response(JSON.stringify({ detail: { code: "not_loaded", message: "The picture is too large." } }), { status: 409 }));
  render(<Item name="avatar" show_as="picture" rule="replaced" />);
  expect(await screen.findByText("The picture is too large.")).toBeVisible();
});

test("a saved text can become a picture without fetching", async () => {
  render(<Item name="avatar" id="area" answer={null} text="https://a.example/a.jpg" />);
  await userEvent.selectOptions(screen.getByLabelText("Show as"), "Picture");
  expect(await screen.findByRole("img")).toBeVisible();
  expect(asked.mock.calls[0][0]).toBe("/api/areas/area/picture");
});

test("a saved picture is the kept one", () => {
  render(<Item name="avatar" id="area" answer={null} show_as="picture" rule="replaced" address="https://a.example/a.jpg" picture_id="p" />);
  expect(screen.getByRole("img")).toHaveAttribute("src", "/api/pictures/p");
  expect(asked).not.toHaveBeenCalled();
});

test("a video shows its file, and a hint if its address says little", async () => {
  render(<Item name="clip" show_as="video" rule="other_file" />);
  expect(screen.getByText("Now: a.example/get")).toBeVisible();
  const hint = /If this address is new each time/;
  expect(screen.getByText(hint)).toBeVisible();
  await userEvent.selectOptions(screen.getByLabelText("Tell me when"), "it disappears or comes back");
  expect(screen.queryByText(hint)).toBeNull();
});

test("no hint for a file with an ending", () => {
  render(<Item name="avatar" show_as="video" rule="other_file" />);
  expect(screen.getByText("Now: a.jpg")).toBeVisible();
  expect(screen.queryByText(/If this address is new/)).toBeNull();
});
