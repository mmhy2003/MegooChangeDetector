import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";

import { ModelForm } from "@/app/(app)/settings/ai/model-form";
import { api, ApiError } from "@/lib/api";
import type { AiModel } from "@/lib/types";

vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh: vi.fn() }) }));
vi.mock("@/lib/api", async (original) => ({ ...(await original<object>()), api: vi.fn() }));

const sent = vi.mocked(api);
beforeEach(() => void sent.mockReset().mockResolvedValue({}));

const choose = (provider: string) => fireEvent.change(screen.getByLabelText("Provider"), { target: { value: provider } });
const type = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
const save = (name = "Add") => fireEvent.click(screen.getByRole("button", { name }));

test("asks for what the provider needs, and no more", () => {
  render(<ModelForm onDone={vi.fn()} />);
  expect(screen.getByLabelText("Key")).toBeRequired();
  expect(screen.queryByLabelText("Address")).toBeNull();
  choose("ollama");
  expect(screen.queryByLabelText("Key")).toBeNull();
  expect(screen.getByLabelText("Address")).toHaveValue("http://host.docker.internal:11434");
  choose("other");
  expect(screen.getByLabelText("Address")).toHaveValue("");
  expect(screen.getByLabelText("Key")).not.toBeRequired();
});

test("explains what is sent before it goes on", async () => {
  const done = vi.fn();
  render(<ModelForm onDone={done} />);
  type("Model", "gpt-6-luna");
  type("Key", "sk-1");
  sent.mockRejectedValueOnce(new ApiError(422, "explain_first", "The text will be sent to OpenAI."));
  save();
  expect(await screen.findByText("The text will be sent to OpenAI.")).toBeVisible();
  expect(done).not.toHaveBeenCalled();
  save("Agree and add");
  await waitFor(() => expect(done).toHaveBeenCalled());
  const body = { provider: "openai", model: "gpt-6-luna", name: "", key: "sk-1", address: null };
  expect(sent.mock.calls).toEqual([
    ["/api/ai/models", { method: "POST", body: { ...body, understood: false } }],
    ["/api/ai/models", { method: "POST", body: { ...body, understood: true } }],
  ]);
});

test("another provider has to be agreed to again", async () => {
  render(<ModelForm onDone={vi.fn()} />);
  type("Model", "m");
  type("Key", "k");
  sent.mockRejectedValueOnce(new ApiError(422, "explain_first", "To OpenAI."));
  save();
  await screen.findByText("To OpenAI.");
  choose("anthropic");
  expect(screen.queryByText("To OpenAI.")).toBeNull();
  expect(screen.getByRole("button", { name: "Add" })).toBeVisible();
});

test("editing leaves the key alone unless a new one is typed", async () => {
  const model = { id: "1", name: "Mine", provider: "openai", model: "a", address: null, has_key: true } as AiModel;
  render(<ModelForm model={model} onDone={vi.fn()} />);
  expect(screen.getByLabelText("Key")).not.toBeRequired();
  type("Model", "b");
  save("Save");
  await waitFor(() => expect(sent).toHaveBeenCalled());
  const body = { provider: "openai", model: "b", name: "Mine", address: null, understood: false };
  expect(sent).toHaveBeenCalledWith("/api/ai/models/1", { method: "PATCH", body });
});

test("a hosted model can become one of Ollama's, without its key", async () => {
  const model = { id: "1", name: "Mine", provider: "openai", model: "a", address: null, has_key: true } as AiModel;
  render(<ModelForm model={model} onDone={vi.fn()} />);
  choose("ollama");
  save("Save");
  await waitFor(() => expect(sent).toHaveBeenCalled());
  expect(sent.mock.calls[0][1]?.body).toMatchObject({ provider: "ollama", key: null });
});

test("a new address goes without the old key, unless one is typed", async () => {
  const model = { id: "1", name: "Mine", provider: "other", model: "a", address: "http://a/v1", has_key: true } as AiModel;
  render(<ModelForm model={model} onDone={vi.fn()} />);
  expect(screen.getByText("Leave it empty to keep the one that's stored.")).toBeVisible();
  type("Address", "http://b/v1");
  expect(screen.getByText("The stored key belongs to the old address. Enter the one for this address, if it needs one.")).toBeVisible();
  save("Save");
  await waitFor(() => expect(sent).toHaveBeenCalled());
  expect(sent.mock.calls[0][1]?.body).toMatchObject({ address: "http://b/v1", key: null });
});

test("another provider needs its own key", () => {
  const model = { id: "1", name: "Mine", provider: "openai", model: "a", address: null, has_key: true } as AiModel;
  render(<ModelForm model={model} onDone={vi.fn()} />);
  choose("anthropic");
  expect(screen.getByLabelText("Key")).toBeRequired();
});
