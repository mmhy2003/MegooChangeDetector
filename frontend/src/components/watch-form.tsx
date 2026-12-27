"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useId, useState, type ReactNode } from "react";

import { Field, Form, FormError, ProblemMessage, useSend } from "@/components/form";
import { LoginChoice } from "@/components/login-choice";
import { Picker, type Picked } from "@/components/picker/picker";
import { usePreview, type Wanted } from "@/components/picker/use-preview";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { SELECT } from "@/components/ui/select";
import { api } from "@/lib/api";
import { isLocal, type AiModel, type Area, type Loading, type Login, type Suggestion, type Watch } from "@/lib/types";

const UNITS = { minutes: 1, hours: 60, days: 60 * 24 };
type Unit = keyof typeof UNITS;

const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

const LOADING: Record<Loading, string> = {
  automatic: "Automatic",
  quick: "Quickly, without scripts",
  browser: "Always in the browser",
};

const AS_IN_SETTINGS = { "": "As in Settings", on: "On", off: "Off" };
const fromChoice = (value: string) => (value ? value === "on" : null);
const toChoice = (on?: boolean | null) => (on == null ? "" : on ? "on" : "off");

type EditedArea = {
  key: string;
  id?: string;
  name: string;
  selector: string | null;
  exact: boolean;
  text: string | null;
  may_disappear: boolean;
  suggested?: boolean; // by AI, and not touched since
};

const newKey = () => crypto.getRandomValues(new Uint32Array(2)).join("-");

function interval(minutes: number): [number, Unit] {
  const unit = (["days", "hours", "minutes"] as const).find((u) => minutes % UNITS[u] === 0)!;
  return [minutes / UNITS[unit], unit];
}

type Props = {
  logins: Login[];
  models: AiModel[];
  watch?: Watch;
  pickAgain?: Area; // can't be found any more
  askAi?: boolean; // to find it
};

/** Creates a watch, or edits the one it's given. */
export function WatchForm({ logins, models, watch, pickAgain, askAi = false }: Props) {
  const router = useRouter();
  const urlId = useId();
  const wishId = useId();
  const formId = useId();
  const [url, setUrl] = useState(watch?.url ?? "");
  const [name, setName] = useState(watch?.name ?? "");
  const [login, setLogin] = useState(watch?.login?.id ?? null);
  const [areas, setAreas] = useState<EditedArea[]>(() => (watch?.areas ?? []).map((area) => ({ ...area, key: area.id })));
  const [unsaved, setUnsaved] = useState(false);
  const [replace, setReplace] = useState(pickAgain?.id);
  const [wish, setWish] = useState(watch?.wish ?? "");
  const [ai, setAi] = useState(watch?.ai_off ? "off" : (watch?.ai_model_id ?? "")); // "": as in Settings
  const [aiMessage, setAiMessage] = useState<string>();
  // If AI is asked as soon as the page is there, the picker starts folded. Typing never folds it.
  const [folds, setFolds] = useState(askAi);
  const [byHand, setByHand] = useState(false); // it was opened

  const model = ai === "off" ? undefined : models.find((model) => (ai ? model.id === ai : model.is_default));
  const canAsk = model?.state === "ready";
  const wanted: Wanted = { wish, ai_model_id: ai || null };

  const onSuggestion = useCallback(({ areas: found, message }: Suggestion) => {
    setAiMessage(message ?? undefined);
    if (found.length === 0) {
      setByHand(true);
      return;
    }
    setUnsaved(true);
    if (replace) {
      const [{ selector, exact, text }] = found;
      setAreas((areas) => areas.map((area) => (area.id === replace ? { ...area, selector, exact, text, suggested: true } : area)));
      setReplace(undefined);
      return;
    }
    setAreas((areas) => {
      // What AI found before was for another question. What the user picked or changed stays.
      const kept = areas.filter((area) => !area.suggested);
      const fresh = found.filter(({ selector }) => !kept.some((area) => area.selector === selector));
      return [...kept, ...fresh.map((area) => ({ ...area, key: newKey(), suggested: true }))];
    });
  }, [replace]);
  const page = usePreview(onSuggestion);
  const [every, unit] = interval(watch?.every_minutes ?? 60);

  const { problem, sending, onSubmit } = useSend(async (values, form) => {
    const days = new FormData(form).getAll("day").map(Number);
    const body = {
      url,
      name,
      areas: areas.map(({ id, name, selector, exact, may_disappear }) => ({ id, name, selector, exact, may_disappear })),
      tags: values.tags.split(","),
      every_minutes: Math.round(Number(values.every) * UNITS[values.unit as Unit]),
      active_from: values.from || null,
      active_to: values.until || null,
      active_days: days.length === 7 ? [] : days,
      login_id: login,
      wish,
      ai_off: ai === "off",
      ai_model_id: ai === "off" ? null : ai || null,
      // The field isn't there with a login, which always needs the browser.
      ...(values.loading && { loading: values.loading }),
      push: fromChoice(values.push),
      telegram: fromChoice(values.telegram),
    };
    const saved = await api<Watch>(watch ? `/api/watches/${watch.id}` : "/api/watches", {
      method: watch ? "PATCH" : "POST",
      body,
    });
    setUnsaved(false);
    router.push(`/watches/${saved.id}`);
    router.refresh();
  });

  const { load } = page;
  useEffect(() => {
    if (!pickAgain || !watch) return;
    const find = { name: pickAgain.name, text: (pickAgain.text ?? "").slice(0, 1000) };
    void load(watch.url, watch.login?.id, askAi ? { wish: watch.wish, ai_model_id: watch.ai_model_id, find } : undefined);
  }, [pickAgain, askAi, watch, load]);

  function add({ selector, text, name }: Picked, exact = selector !== null) {
    setUnsaved(true);
    if (replace) {
      setAreas((areas) => areas.map((area) => (area.id === replace ? { ...area, selector, exact, text, suggested: false } : area)));
      setReplace(undefined);
      return;
    }
    setAreas((areas) => {
      if (areas.some((area) => area.selector === selector)) return areas;
      const area = { selector, exact, text, name: name ?? `Area ${areas.length + 1}`, may_disappear: false };
      return [...areas, { ...area, key: newKey() }];
    });
  }

  function change(key: string, changed: Partial<EditedArea>) {
    setAreas((areas) => areas.map((area) => (area.key === key ? { ...area, ...changed, suggested: false } : area)));
  }

  function loadPage(login: string | null) {
    setAiMessage(undefined);
    // Only while nothing has been chosen: loading the page again must not add anything by itself.
    const ask = canAsk && wish.trim() !== "" && areas.every((area) => area.suggested);
    setFolds(ask);
    setByHand(false);
    void page.load(url, login, ask ? wanted : undefined);
  }

  const picker = page.preview && (
    <Picker key={page.preview.id} preview={page.preview} watched={areas.map((area) => area.selector)} onPick={(picked) => {
      if (!name) setName(page.preview!.title.slice(0, 100));
      add(picked);
    }} />
  );

  return (
    <div className="grid max-w-3xl gap-6 px-4 pb-8 sm:px-6" data-unsaved={unsaved || undefined} onChange={() => setUnsaved(true)}>
      {/* A form of its own, so that Enter loads the page. */}
      <form
        className="grid gap-1.5"
        onSubmit={(event) => {
          event.preventDefault();
          if (!page.loading) loadPage(login);
        }}
      >
        <Label htmlFor={urlId}>Page</Label>
        <div className="flex flex-col gap-2 sm:flex-row">
          <Input
            id={urlId}
            value={url}
            onChange={(event) => setUrl(event.target.value)}
            placeholder="example.com/orders"
            inputMode="url"
            autoCapitalize="none"
            autoComplete="off"
            spellCheck={false}
            required
            aria-invalid={page.error ? true : undefined}
          />
          <Button type="submit" disabled={page.loading} variant={page.preview ? "outline" : "default"}>
            Load page
          </Button>
        </div>
        <p role="status" className="text-sm text-muted-foreground empty:hidden">
          {page.loading && "Opening the page…"}
        </p>
        <FormError>{page.error}</FormError>
      </form>
      <LoginChoice
        logins={logins}
        value={login}
        url={url}
        suggested={page.needsLogin}
        onChange={(chosen) => {
          setUnsaved(true);
          setLogin(chosen);
          // Someone else sees something else.
          if (url && (page.preview || page.error)) loadPage(chosen);
        }}
      />

      {models.length > 0 && ai !== "off" ? (
        <div className="grid gap-1.5">
          <Label htmlFor={wishId}>Tell me when</Label>
          <div className="flex flex-col gap-2 sm:flex-row sm:items-start">
            <textarea
              id={wishId}
              value={wish}
              onChange={(event) => setWish(event.target.value)}
              placeholder="the price falls below 500"
              aria-describedby={`${wishId}-hint`}
              maxLength={500}
              rows={2}
              dir="auto"
              className="min-h-11 w-full min-w-0 rounded-lg border border-input bg-card px-3 py-2 text-base outline-none placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50"
            />
            {page.preview && canAsk && (
              <Button
                type="button"
                variant="outline"
                disabled={!wish.trim() || page.searching || page.loading}
                onClick={() => {
                  setAiMessage(undefined);
                  void page.suggest(page.preview!.id, wanted);
                }}
              >
                Find it
              </Button>
            )}
          </div>
          <p id={`${wishId}-hint`} className="text-sm text-muted-foreground">
            In your own words. Leave it empty to hear about every change.
            {!canAsk && " AI isn't working at the moment, so you hear about every change anyway."}
          </p>
        </div>
      ) : (
        models.length === 0 && (
          <p className="text-sm text-muted-foreground">
            Want to describe in words what matters? Add an AI model in{" "}
            <Link href="/settings#ai" className="font-medium text-foreground underline underline-offset-4">
              Settings
            </Link>
            .
          </p>
        )
      )}

      <p role="status" className="text-sm empty:hidden">
        {page.searching && `Looking for it on the page… ${model && isLocal(model) ? "This can take a few minutes." : ""}`}
      </p>
      <FormError>{aiMessage}</FormError>

      {replace && !page.preview && !askAi && <PickAgainHint name={pickAgain!.name} />}
      {picker && !folds && (
        <Section title="What to watch">
          {replace && <PickAgainHint name={pickAgain!.name} />}
          {picker}
        </Section>
      )}

      {areas.length > 0 && (
        <Section title={areas.every((area) => area.suggested) ? "Found on the page" : "What you're watching"}>
          <ul aria-label="What you're watching" className="grid gap-3">
            {areas.map((area) => (
              <AreaItem
                key={area.key}
                form={formId}
                area={area}
                onChange={(changed) => change(area.key, changed)}
                onRemove={() => {
                  setUnsaved(true);
                  setAreas((areas) => areas.filter((other) => other.key !== area.key));
                }}
              />
            ))}
          </ul>
        </Section>
      )}

      {picker && folds && (
        <details open={byHand} onToggle={(event) => setByHand(event.currentTarget.open)} className="group min-w-0 rounded-lg border bg-card">
          <summary className="flex min-h-11 cursor-pointer items-center rounded-lg px-3 font-medium outline-offset-2 focus-visible:outline-2">
            Pick the area myself
          </summary>
          <div className="grid min-w-0 gap-2 border-t p-3">
            {replace && <PickAgainHint name={pickAgain!.name} />}
            {byHand && picker}
          </div>
        </details>
      )}

      <Form id={formId} problem={problem} onSubmit={onSubmit} className="grid gap-6">
        <details className="group rounded-lg border bg-card">
          <summary className="flex min-h-11 cursor-pointer items-center rounded-lg px-3 font-medium outline-offset-2 focus-visible:outline-2">
            More options
          </summary>
          <div className="grid gap-5 border-t p-3">
            <Field label="Name of the watch" value={name} onChange={(event) => setName(event.target.value)} maxLength={100} hint="The title of the page if you leave it empty." />
            <div className="grid grid-cols-2 gap-2">
              <Field label="Check every" name="every" type="number" inputMode="numeric" min={1} required defaultValue={every} problems={["too_often"]} />
              <Choice label="Unit" name="unit" defaultValue={unit} options={{ minutes: "minutes", hours: "hours", days: "days" }} />
            </div>
            <fieldset className="grid gap-2">
              <legend className="mb-1.5 text-sm font-medium">Only between these hours</legend>
              <div className="grid grid-cols-2 gap-2">
                <Field label="From" name="from" type="time" defaultValue={watch?.active_from ?? ""} />
                <Field label="Until" name="until" type="time" defaultValue={watch?.active_to ?? ""} />
              </div>
            </fieldset>
            <fieldset>
              <legend className="mb-1.5 text-sm font-medium">Only on these days</legend>
              <div className="grid grid-cols-2 gap-x-3 sm:grid-cols-4">
                {DAYS.map((day, i) => (
                  <Check key={day} label={day} name="day" value={i} defaultChecked={watch?.active_days.includes(i)} />
                ))}
              </div>
            </fieldset>
            <div className="grid grid-cols-2 gap-2">
              <Choice label="App alerts" name="push" defaultValue={toChoice(watch?.push)} options={AS_IN_SETTINGS} />
              <Choice label="Telegram" name="telegram" defaultValue={toChoice(watch?.telegram)} options={AS_IN_SETTINGS} />
            </div>
            <Field label="Tags" name="tags" defaultValue={watch?.tags.join(", ")} hint="Separated by commas." autoComplete="off" />
            {models.length > 0 && (
              <Choice
                label="AI"
                value={ai}
                onChange={(event) => setAi(event.target.value)}
                options={{ "": "As in Settings", ...Object.fromEntries(models.map(({ id, name }) => [id, name])), off: "Off, tell me about every change" }}
              />
            )}
            {!login && <Choice label="How to load the page" name="loading" defaultValue={watch?.loading ?? "automatic"} options={LOADING} />}
            <SelectorField onAdd={(selector) => add({ selector, text: "", name: null }, false)} />
          </div>
        </details>

        <ProblemMessage />
        <Button type="submit" disabled={sending}>
          {watch ? "Save" : "Start watching"}
        </Button>
      </Form>
    </div>
  );
}

function PickAgainHint({ name }: { name: string }) {
  return (
    <p className="rounded-lg bg-attention-surface px-3 py-2.5 text-sm wrap-anywhere text-attention-surface-foreground">
      Tap on “{name}” to pick it again.
    </p>
  );
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="grid min-w-0 gap-2">
      <h2 className="font-semibold">{title}</h2>
      {children}
    </section>
  );
}

/** `form` is the form it belongs to, which is further down on the page. */
function AreaItem({ form, area, onChange, onRemove }: { form: string; area: EditedArea; onChange: (changed: Partial<EditedArea>) => void; onRemove: () => void }) {
  return (
    <li className="grid gap-3 rounded-lg border bg-card p-3">
      <Field form={form} label="Name" value={area.name} onChange={(event) => onChange({ name: event.target.value })} maxLength={100} required />
      <p className="line-clamp-2 text-sm wrap-anywhere text-muted-foreground" dir="auto">
        {area.text || (area.suggested ? "Empty now" : (area.selector ?? "Everything on the page"))}
      </p>
      <div className="flex flex-wrap items-center justify-between gap-x-4">
        <Check label="May disappear" checked={area.may_disappear} onChange={(event) => onChange({ may_disappear: event.target.checked })} />
        <Button type="button" variant="ghost" aria-label={`Remove ${area.name}`} onClick={onRemove}>
          Remove
        </Button>
      </div>
    </li>
  );
}

function Check({ label, ...props }: { label: string } & React.ComponentProps<"input">) {
  return (
    <label className="flex min-h-11 cursor-pointer items-center gap-2.5 text-sm">
      <input type="checkbox" className="size-5 shrink-0 accent-primary outline-offset-2 focus-visible:outline-2" {...props} />
      {label}
    </label>
  );
}

function Choice({ label, options, ...props }: { label: string; options: Record<string, string> } & React.ComponentProps<"select">) {
  const id = useId();
  return (
    <div className="grid gap-1.5">
      <Label htmlFor={id}>{label}</Label>
      <select id={id} className={SELECT} {...props}>
        {Object.entries(options).map(([value, text]) => (
          <option key={value} value={value}>
            {text}
          </option>
        ))}
      </select>
    </div>
  );
}

function SelectorField({ onAdd }: { onAdd: (selector: string) => void }) {
  const id = useId();
  const [selector, setSelector] = useState("");
  const add = () => {
    if (!selector.trim()) return;
    onAdd(selector.trim());
    setSelector("");
  };
  return (
    <div className="grid gap-1.5">
      <Label htmlFor={id}>CSS selector or XPath</Label>
      <div className="flex gap-2">
        <Input
          id={id}
          value={selector}
          onChange={(event) => setSelector(event.target.value)}
          onKeyDown={(event) => {
            if (event.key !== "Enter") return;
            event.preventDefault(); // or it would save the watch
            add();
          }}
          autoCapitalize="none"
          autoComplete="off"
          spellCheck={false}
          className="font-mono"
        />
        <Button type="button" variant="outline" onClick={add}>
          Add
        </Button>
      </div>
      <p className="text-sm text-muted-foreground">For experts: watch a part of the page without tapping on it.</p>
    </div>
  );
}
