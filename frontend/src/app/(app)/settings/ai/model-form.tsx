"use client";

import { useRouter } from "next/navigation";
import { useId, useState } from "react";

import { Field, Form, PasswordField, ProblemMessage, useSend } from "@/components/form";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { SELECT } from "@/components/ui/select";
import { api, ApiError } from "@/lib/api";
import type { AiModel, AiProvider } from "@/lib/types";

type About = { label: string; example: string; address?: string };

export const PROVIDERS: Record<AiProvider, About> = {
  openai: { label: "OpenAI", example: "gpt-6-luna" },
  anthropic: { label: "Anthropic", example: "claude-haiku-5-5" },
  gemini: { label: "Google Gemini", example: "gemini-3.8-flash" },
  mistral: { label: "Mistral", example: "mistral-small-latest" },
  openrouter: { label: "OpenRouter", example: "anthropic/claude-haiku-5.5" },
  ollama: { label: "Ollama, on a computer of yours", example: "qwen3.5:4b", address: "http://host.docker.internal:11434" },
  other: { label: "Another one that works like OpenAI's", example: "my-model", address: "" },
};

/** Adds a model, or changes the one it's given. */
export function ModelForm({ model, onDone }: { model?: AiModel; onDone: () => void }) {
  const router = useRouter();
  const providerId = useId();
  const [provider, setProvider] = useState<AiProvider>(model?.provider ?? "openai");
  // What the user has to agree to first: where the texts of pages go.
  const [explanation, setExplanation] = useState<string>();
  const { example, address } = PROVIDERS[provider];

  const { problem, sending, onSubmit } = useSend(async (values) => {
    const body = {
      provider,
      model: values.model,
      name: values.name,
      address: values.address ?? null,
      understood: explanation !== undefined,
      ...((values.key || !model) && { key: values.key || null }),
    };
    try {
      await api(model ? `/api/ai/models/${model.id}` : "/api/ai/models", { method: model ? "PATCH" : "POST", body });
    } catch (error) {
      if (!(error instanceof ApiError && error.code === "explain_first")) throw error;
      setExplanation(error.message);
      return;
    }
    onDone();
    router.refresh();
  });

  const action = model ? "Save" : "Add";
  return (
    <Form problem={problem} onSubmit={onSubmit} className="grid gap-3">
      <div className="grid gap-1.5">
        <Label htmlFor={providerId}>Provider</Label>
        <select
          id={providerId}
          className={SELECT}
          value={provider}
          onChange={(event) => {
            setProvider(event.target.value as AiProvider);
            setExplanation(undefined);
          }}
        >
          {Object.entries(PROVIDERS).map(([value, { label }]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </select>
      </div>
      {address !== undefined && (
        <Field
          key={provider}
          label="Address"
          name="address"
          defaultValue={(provider === model?.provider && model.address) || address}
          problems={["address_missing", "unusable_address"]}
          hint={provider === "ollama" ? "This one is right if Ollama runs on the same computer as Megoo." : "It usually ends in /v1."}
          onChange={() => setExplanation(undefined)}
          inputMode="url"
          autoComplete="off"
          autoCapitalize="none"
          spellCheck={false}
          required
        />
      )}
      <Field
        label="Model"
        name="model"
        defaultValue={model?.model}
        hint={`For example: ${example}`}
        autoComplete="off"
        autoCapitalize="none"
        spellCheck={false}
        maxLength={200}
        required
      />
      {provider !== "ollama" && (
        <PasswordField
          label="Key"
          name="key"
          problems={["key_missing", "key_again"]}
          hint={model?.has_key ? "Leave it empty to keep the one that's stored." : "It's stored encrypted, and never shown again."}
          autoComplete="off"
          required={provider !== "other" && !model?.has_key}
        />
      )}
      <Field label="Name" name="name" defaultValue={model?.name} hint="Optional." maxLength={60} autoComplete="off" />
      <ProblemMessage />
      {explanation && (
        <p role="alert" className="rounded-lg bg-attention-surface px-3 py-2.5 text-sm text-attention-surface-foreground">
          {explanation}
        </p>
      )}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" disabled={sending}>
          {explanation ? `Agree and ${action.toLowerCase()}` : action}
        </Button>
        <Button type="button" variant="ghost" onClick={onDone}>
          Cancel
        </Button>
      </div>
    </Form>
  );
}
