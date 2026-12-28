"use client";

import { useState } from "react";

import { ModelForm, PROVIDERS } from "@/app/(app)/settings/ai/model-form";
import { FormError } from "@/components/form";
import { Button } from "@/components/ui/button";
import { useAction } from "@/components/use-action";
import { api } from "@/lib/api";
import type { AiModel } from "@/lib/types";

const count = (n: number) => n.toLocaleString("en");

export function Models({ models }: { models: AiModel[] }) {
  const [adding, setAdding] = useState(false);
  return (
    <>
      {models.length > 0 && (
        <ul className="grid gap-3">
          {models.map((model) => (
            <Model key={model.id} model={model} />
          ))}
        </ul>
      )}
      {adding ? (
        <div className="rounded-xl border bg-card p-3">
          <ModelForm onDone={() => setAdding(false)} />
        </div>
      ) : (
        <Button variant="outline" onClick={() => setAdding(true)}>
          Add a model
        </Button>
      )}
    </>
  );
}

function Model({ model }: { model: AiModel }) {
  const { busy, error, act } = useAction();
  const [editing, setEditing] = useState(false);
  const path = `/api/ai/models/${model.id}`;
  return (
    <li className="grid gap-2 rounded-xl border bg-card p-3" aria-label={model.name}>
      {editing ? (
        <ModelForm model={model} onDone={() => setEditing(false)} />
      ) : (
        <>
          <div className="flex min-w-0 flex-wrap items-baseline justify-between gap-x-3">
            <h2 className="min-w-0 font-semibold wrap-anywhere">{model.name}</h2>
            {model.is_default && <span className="text-sm text-muted-foreground">Default</span>}
          </div>
          <p className="text-sm wrap-anywhere text-muted-foreground">
            {[PROVIDERS[model.provider].label, model.name !== model.model && model.model, model.address].filter(Boolean).join(" · ")}
          </p>
          <p role="status" className="text-sm font-medium empty:hidden">
            {model.state === "trying" ? "Trying it now…" : model.state === "ready" && !model.problem && "Works."}
          </p>
          {model.state !== "trying" && <FormError>{model.problem}</FormError>}
          {model.note && <p className="text-sm">{model.note}</p>}
          <p className="text-sm text-muted-foreground">
            This month: {count(model.requests)} {model.requests === 1 ? "request" : "requests"}, {count(model.tokens_in + model.tokens_out)} tokens
          </p>
          <div className="flex flex-wrap gap-2">
            <Button variant="outline" disabled={busy || model.state === "trying"} onClick={() => act(() => api(`${path}/try`, { method: "POST" }))}>
              Try it
            </Button>
            <Button variant="outline" onClick={() => setEditing(true)}>
              Edit
            </Button>
            {!model.is_default && (
              <Button variant="outline" disabled={busy} onClick={() => act(() => api(`${path}/default`, { method: "POST" }))}>
                Make default
              </Button>
            )}
            <Button variant="ghost" disabled={busy} onClick={() => act(() => api(path, { method: "DELETE" }))}>
              Delete
            </Button>
          </div>
          <FormError>{error}</FormError>
        </>
      )}
    </li>
  );
}
