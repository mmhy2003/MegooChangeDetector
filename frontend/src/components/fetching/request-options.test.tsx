import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useEffect, useState } from "react";
import { expect, test } from "vitest";

import { RequestOptions } from "@/components/fetching/request-options";
import { requestFrom, toSend, type EditedRequest } from "@/lib/request";

let sent: ReturnType<typeof toSend>;

function Options({ saved }: { saved?: Parameters<typeof requestFrom>[0] }) {
  const [request, setRequest] = useState<EditedRequest>(requestFrom(saved ?? null));
  useEffect(() => void (sent = toSend(request)));
  return <RequestOptions value={request} onChange={setRequest} isOpen onOpen={() => {}} />;
}

const SAVED = { method: "POST" as const, body: "{}", headers: ["Authorization"], params: ["api_key"] };
const headers = () => within(screen.getByRole("group", { name: "Headers" }));

test("adding and removing a header", async () => {
  render(<Options />);
  expect(sent).toEqual({ method: "GET", body: "", headers: [], params: [] });
  await userEvent.click(screen.getByRole("button", { name: "Add header" }));
  expect(headers().getByLabelText("Name")).toHaveFocus();
  await userEvent.type(headers().getByLabelText("Name"), "X-Key");
  await userEvent.type(headers().getByLabelText("Value of X-Key"), "abc");
  expect(sent.headers).toEqual([{ name: "X-Key", value: "abc" }]);
  await userEvent.click(headers().getByRole("button", { name: "Remove X-Key" }));
  expect(sent.headers).toEqual([]);
});

test("a row that was left empty isn't sent", async () => {
  render(<Options />);
  await userEvent.click(screen.getByRole("button", { name: "Add parameter" }));
  expect(sent.params).toEqual([]);
});

test("a value is hidden until the user wants to see it", async () => {
  render(<Options />);
  await userEvent.click(screen.getByRole("button", { name: "Add header" }));
  await userEvent.type(headers().getByLabelText("Name"), "X-Key");
  const value = headers().getByLabelText("Value of X-Key");
  expect(value).toHaveAttribute("type", "password");
  expect(value).toHaveAttribute("autocomplete", "off");
  await userEvent.click(headers().getByRole("button", { name: "Show the value of X-Key" }));
  expect(value).toHaveAttribute("type", "text");
});

test("a saved value stays until it's replaced", async () => {
  render(<Options saved={SAVED} />);
  expect(sent).toEqual({ method: "POST", body: "{}", headers: [{ name: "Authorization", value: null }], params: [{ name: "api_key", value: null }] });
  expect(headers().getByText("Saved")).toBeVisible();
  expect(headers().queryByLabelText("Value of Authorization")).toBeNull();
  await userEvent.click(headers().getByRole("button", { name: "Replace the value of Authorization" }));
  const value = headers().getByLabelText("Value of Authorization");
  expect(value).toHaveFocus();
  expect(sent.headers).toEqual([{ name: "Authorization", value: null }]); // nothing is lost yet
  expect(headers().getByText("Leave it empty to keep the saved one.")).toBeVisible();
  await userEvent.type(value, "new");
  expect(sent.headers).toEqual([{ name: "Authorization", value: "new" }]);
  await userEvent.click(screen.getByRole("button", { name: "Remove api_key" }));
  expect(sent.params).toEqual([]);
});

test("a saved value keeps its name", async () => {
  render(<Options saved={SAVED} />);
  expect(headers().getByLabelText("Name")).toHaveAttribute("readonly");
});

test("only POST sends a text", async () => {
  render(<Options />);
  expect(screen.queryByLabelText("Text to send")).toBeNull();
  await userEvent.selectOptions(screen.getByLabelText("Method"), "POST");
  expect(screen.getByText("Only for requests that ask for something. It's sent again at every check.")).toBeVisible();
  await userEvent.type(screen.getByLabelText("Text to send"), "abc");
  expect(sent).toMatchObject({ method: "POST", body: "abc" });
  await userEvent.selectOptions(screen.getByLabelText("Method"), "GET");
  expect(sent.method).toBe("GET");
});
