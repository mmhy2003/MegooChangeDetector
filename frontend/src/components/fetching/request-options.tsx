import { Eye, EyeOff, Plus, X } from "lucide-react";
import { useId, useState } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { SELECT } from "@/components/ui/select";
import { newPair, type EditedPair, type EditedRequest } from "@/lib/request";
import type { Method } from "@/lib/types";

type Props = {
  value: EditedRequest;
  onChange: (value: EditedRequest) => void;
  isOpen: boolean;
  onOpen: (isOpen: boolean) => void;
};

/** How the API is asked. All values of headers and parameters are secret. */
export function RequestOptions({ value, onChange, isOpen, onOpen }: Props) {
  const id = useId();
  const change = (changed: Partial<EditedRequest>) => onChange({ ...value, ...changed });
  return (
    <details open={isOpen} onToggle={(event) => onOpen(event.currentTarget.open)} className="group min-w-0 rounded-lg border bg-card">
      <summary className="flex min-h-11 cursor-pointer items-center rounded-lg px-3 font-medium outline-offset-2 focus-visible:outline-2">Request options</summary>
      <div className="grid gap-5 border-t p-3">
        <div className="grid gap-1.5">
          <Label htmlFor={`${id}-method`}>Method</Label>
          <select
            id={`${id}-method`}
            className={SELECT}
            value={value.method}
            onChange={(event) => change({ method: event.target.value as Method })}
            aria-describedby={value.method === "POST" ? `${id}-post` : undefined}
          >
            <option>GET</option>
            <option>POST</option>
          </select>
          {value.method === "POST" && (
            <p id={`${id}-post`} className="text-sm text-muted-foreground">
              Only for requests that ask for something. It&apos;s sent again at every check.
            </p>
          )}
        </div>
        <Pairs title="Headers" add="Add header" value={value.headers} onChange={(headers) => change({ headers })} />
        <Pairs title="Address parameters" hint="For APIs that want the key in the address, such as ?api_key=…" add="Add parameter" value={value.params} onChange={(params) => change({ params })} />
        {value.method === "POST" && (
          <div className="grid gap-1.5">
            <Label htmlFor={`${id}-body`}>Text to send</Label>
            <textarea
              id={`${id}-body`}
              value={value.body}
              onChange={(event) => change({ body: event.target.value })}
              aria-describedby={`${id}-body-hint`}
              maxLength={10_000}
              rows={4}
              autoCapitalize="none"
              autoComplete="off"
              spellCheck={false}
              className="min-h-11 w-full min-w-0 rounded-lg border border-input bg-card px-3 py-2 font-mono text-base outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50"
            />
            <p id={`${id}-body-hint`} className="text-sm text-muted-foreground">
              It isn&apos;t hidden, so put keys into the headers.
            </p>
          </div>
        )}
        <p className="text-sm text-muted-foreground">The values of headers and parameters are stored encrypted, and never shown again.</p>
      </div>
    </details>
  );
}

function Pairs({ title, hint, add, value, onChange }: { title: string; hint?: string; add: string; value: EditedPair[]; onChange: (value: EditedPair[]) => void }) {
  const [fresh, setFresh] = useState<string>(); // gets the focus
  return (
    <fieldset className="grid min-w-0 gap-3">
      <legend className="mb-1.5 text-sm font-medium">{title}</legend>
      {hint && <p className="-mt-1 text-sm text-muted-foreground">{hint}</p>}
      {value.map((pair) => (
        <PairFields
          key={pair.key}
          pair={pair}
          autoFocus={pair.key === fresh}
          onChange={(changed) => onChange(value.map((other) => (other.key === pair.key ? { ...other, ...changed } : other)))}
          onRemove={() => onChange(value.filter((other) => other.key !== pair.key))}
        />
      ))}
      <Button
        type="button"
        variant="outline"
        className="justify-self-start"
        onClick={() => {
          const pair = newPair();
          setFresh(pair.key);
          onChange([...value, pair]);
        }}
      >
        <Plus aria-hidden="true" />
        {add}
      </Button>
    </fieldset>
  );
}

function PairFields({ pair, autoFocus, onChange, onRemove }: { pair: EditedPair; autoFocus: boolean; onChange: (changed: Partial<EditedPair>) => void; onRemove: () => void }) {
  const id = useId();
  const [isShown, setIsShown] = useState(false);
  const [isReplacing, setIsReplacing] = useState(false);
  const which = pair.name || "this one";
  const Icon = isShown ? EyeOff : Eye;
  return (
    <div className="grid min-w-0 grid-cols-[minmax(0,1fr)_auto] items-end gap-x-1 gap-y-2 sm:grid-cols-[minmax(0,2fr)_minmax(0,3fr)_auto]">
      <div className="grid gap-1.5">
        <Label htmlFor={id}>Name</Label>
        <Input
          id={id}
          value={pair.name}
          onChange={(event) => onChange({ name: event.target.value })}
          // The value belongs to this name.
          readOnly={pair.isSaved}
          autoFocus={autoFocus}
          autoCapitalize="none"
          autoComplete="off"
          spellCheck={false}
          maxLength={200}
        />
      </div>
      <Button type="button" variant="ghost" size="icon" aria-label={`Remove ${which}`} onClick={onRemove} className="sm:order-last">
        <X className="size-5" aria-hidden="true" />
      </Button>
      <div className="grid gap-1.5 max-sm:col-span-2">
        {pair.isSaved && !isReplacing ? (
          <div className="flex min-h-11 flex-wrap items-center justify-between gap-x-2 rounded-lg border bg-muted pl-3 text-sm">
            <span>Saved</span>
            <Button
              type="button"
              variant="ghost"
              aria-label={`Replace the value of ${which}`}
              onClick={() => setIsReplacing(true)}
            >
              Replace
            </Button>
          </div>
        ) : (
          <>
            <Label htmlFor={`${id}-value`}>
              Value<span className="sr-only"> of {which}</span>
            </Label>
            <div className="relative">
              <Input
                id={`${id}-value`}
                type={isShown ? "text" : "password"}
                value={pair.value}
                onChange={(event) => onChange({ value: event.target.value })}
                autoFocus={isReplacing}
                aria-describedby={isReplacing ? `${id}-hint` : undefined}
                autoCapitalize="none"
                autoComplete="off"
                data-1p-ignore=""
                data-lpignore="true"
                spellCheck={false}
                maxLength={8000}
                className="pr-12 font-mono"
              />
              <Button type="button" variant="ghost" size="icon" className="absolute inset-y-0 right-0 text-muted-foreground" aria-label={`${isShown ? "Hide" : "Show"} the value of ${which}`} onClick={() => setIsShown(!isShown)}>
                <Icon className="size-5" aria-hidden="true" />
              </Button>
            </div>
            {isReplacing && (
              <p id={`${id}-hint`} className="text-sm text-muted-foreground">
                Leave it empty to keep the saved one.
              </p>
            )}
          </>
        )}
      </div>
    </div>
  );
}
