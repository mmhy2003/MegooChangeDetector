"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useId, useRef, useState, type ReactNode } from "react";

import { Chooser, type Chosen } from "@/components/chooser/chooser";
import { RuleSelect } from "@/components/chooser/rule-choice";
import { usePreview, type Wanted } from "@/components/chooser/use-preview";
import { Field, Form, FormError, ProblemMessage, useSend } from "@/components/form";
import { LoginChoice } from "@/components/login-choice";
import { Steps } from "@/components/steps";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { SELECT } from "@/components/ui/select";
import { api } from "@/lib/api";
import { areSame, needsScripts } from "@/lib/steps";
import { choicesFor, EVERY_CHANGE, isSame, needsBrowser, type Kind } from "@/lib/rules";
import { isLocal, type AiModel, type Area, type Box, type Loading, type Login, type Rule, type Suggestion, type Watch } from "@/lib/types";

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

type EditedArea = Rule & {
  key: string;
  id?: string;
  name: string;
  selector: string | null;
  box: Box | null;
  exact: boolean;
  text: string | null;
  may_disappear: boolean;
  kind: Kind | null; // null: it was chosen another time, or typed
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
  getReady?: boolean; // a step doesn't work any more
};

/** Creates a watch, or edits the one it's given. */
export function WatchForm({ logins, models, watch, pickAgain, askAi = false, getReady = false }: Props) {
  const router = useRouter();
  const urlId = useId();
  const wishId = useId();
  const formId = useId();
  const [url, setUrl] = useState(watch?.url ?? "");
  const [name, setName] = useState(watch?.name ?? "");
  const [login, setLogin] = useState(watch?.login?.id ?? null);
  const [areas, setAreas] = useState<EditedArea[]>(() => (watch?.areas ?? []).map((area) => ({ ...area, key: area.id, kind: area.box ? "box" : area.selector === null ? "page" : null })));
  const [unsaved, setUnsaved] = useState(false);
  const [replace, setReplace] = useState(pickAgain?.id);
  const [wish, setWish] = useState(watch?.wish ?? "");
  const [ai, setAi] = useState(watch?.ai_off ? "off" : (watch?.ai_model_id ?? "")); // "": as in Settings
  const [aiMessage, setAiMessage] = useState<string>();
  const [choosing, setChoosing] = useState(false);
  const opensNext = useRef(false); // the chooser, once the page is there
  const chooseButton = useRef<HTMLButtonElement>(null);

  const model = ai === "off" ? undefined : models.find((model) => (ai ? model.id === ai : model.is_default));
  const canAsk = model?.state === "ready";
  const wanted: Wanted = { wish, ai_model_id: ai || null };

  const onSuggestion = useCallback(({ areas: found, message }: Suggestion) => {
    setAiMessage(message ?? undefined);
    if (found.length === 0) {
      setChoosing(true);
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
      const fresh = found.filter(({ selector }) => !kept.some((area) => area.selector === selector && !area.box));
      return [...kept, ...fresh.map((area) => ({ ...EVERY_CHANGE, ...area, box: null, kind: null, key: newKey(), suggested: true }))];
    });
  }, [replace]);
  const page = usePreview(onSuggestion, ({ needs_login }) => {
    // First the user has to see that a login may be missing.
    if (opensNext.current && !needs_login) setChoosing(true);
    opensNext.current = false;
  });
  const [every, unit] = interval(watch?.every_minutes ?? 60);

  // The steps belong to an address, as it was typed when the page was loaded.
  const [loaded, setLoaded] = useState(watch?.url ?? "");
  const latestSteps = page.preview?.steps ?? watch?.steps ?? [];
  const steps = url === loaded ? latestSteps : [];
  const startsOver = watch !== undefined && !areSame(steps, watch.steps);
  // On the open page, they've said that they want to watch the one that it has led to.
  const moved = page.preview?.url;
  const [last, setLast] = useState(moved);
  if (moved !== last) {
    setLast(moved);
    if (moved && last && page.preview!.live) {
      setUrl(moved);
      setLoaded(moved);
      setUnsaved(true);
    }
  }

  const { problem, sending, onSubmit } = useSend(async (values, form) => {
    const days = new FormData(form).getAll("day").map(Number);
    const body = {
      url,
      name,
      areas: areas.map(({ id, name, selector, box, exact, may_disappear, rule, wanted, point }) => ({ id, name, selector, box, exact, may_disappear, rule, wanted, point })),
      steps,
      tags: values.tags.split(","),
      every_minutes: Math.round(Number(values.every) * UNITS[values.unit as Unit]),
      active_from: values.from || null,
      active_to: values.until || null,
      active_days: days.length === 7 ? [] : days,
      login_id: login,
      wish,
      ai_off: ai === "off",
      ai_model_id: ai === "off" ? null : ai || null,
      // The field isn't there with a login or a rule that always needs the browser.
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
  const hasLoaded = useRef(false); // news draws this screen again, with a new `watch`
  useEffect(() => {
    if (!(pickAgain || getReady) || !watch || hasLoaded.current) return;
    hasLoaded.current = true;
    const find = pickAgain && { name: pickAgain.name, text: (pickAgain.text ?? "").slice(0, 1000) };
    opensNext.current = !askAi;
    void load(watch.url, watch.login?.id, watch.steps, askAi && find ? { wish: watch.wish, ai_model_id: watch.ai_model_id, find } : undefined);
  }, [pickAgain, askAi, getReady, watch, load]);

  function add({ selector, box, text, name, kind, rule, wanted, point }: Chosen, exact = selector !== null) {
    setUnsaved(true);
    if (replace) {
      setAreas((areas) => areas.map((area) => (area.id === replace ? { ...area, selector, box, exact, text, suggested: false } : area)));
      setReplace(undefined);
      return;
    }
    setAreas((areas) => {
      if (areas.some((area) => area.selector === selector && String(area.box) === String(box) && isSame(area, { rule, wanted, point }))) return areas;
      // Without the part, the word isn't there either.
      const area = { selector, box, exact, text, kind, rule, wanted, point, may_disappear: rule === "lacks" };
      return [...areas, { ...area, name: name ?? `Area ${areas.length + 1}`, key: newKey() }];
    });
  }

  function change(key: string, changed: Partial<EditedArea>) {
    setUnsaved(true);
    setAreas((areas) =>
      areas.map((area) => {
        if (area.key !== key) return area;
        // Without the part, the word isn't there either.
        const proposed = changed.rule === "lacks" && area.rule !== "lacks" ? { may_disappear: true } : {};
        return { ...area, ...changed, ...proposed, suggested: false };
      }),
    );
  }

  function remove(key: string) {
    setUnsaved(true);
    setAreas((areas) => areas.filter((area) => area.key !== key));
  }

  /** `opens`: choosing goes on as soon as the page is there, unless AI looks for the parts. */
  function loadPage(login: string | null, opens: boolean) {
    setAiMessage(undefined);
    // Only while nothing has been chosen: loading the page again must not add anything by itself.
    const ask = canAsk && wish.trim() !== "" && areas.every((area) => area.suggested);
    opensNext.current = opens && !ask;
    setLoaded(url);
    void page.load(url, login, steps, ask ? wanted : undefined);
  }

  const alwaysBrowser = areas.some(needsBrowser) || needsScripts(steps);
  const again = areas.find((area) => area.id !== undefined && area.id === replace);

  return (
    <>
      <div className="grid max-w-3xl gap-6 px-4 pb-8 sm:px-6" data-unsaved={unsaved || undefined} onChange={() => setUnsaved(true)}>
        {/* A form of its own, so that Enter loads the page. */}
        <form
          className="grid gap-1.5"
          onSubmit={(event) => {
            event.preventDefault();
            if (!page.loading) loadPage(login, true);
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
            if (url && (page.preview || page.error)) loadPage(chosen, areas.length === 0);
          }}
        />

        {models.length > 0 && ai !== "off" ? (
          <div className="grid gap-1.5">
            <Label htmlFor={wishId}>What matters to you, in your own words</Label>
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
              AI uses this for parts where you want to hear about changes or new entries. Leave it empty to hear about all of them.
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
        {!choosing && <FormError>{aiMessage}</FormError>}

        {areas.length > 0 && (
          <Section title={areas.every((area) => area.suggested) ? "Found on the page" : "What you're watching"}>
            <ul aria-label="What you're watching" className="grid gap-3">
              {areas.map((area) => (
                <AreaItem
                  key={area.key}
                  form={formId}
                  area={area}
                  onChange={(changed) => change(area.key, changed)}
                  onRemove={() => remove(area.key)}
                />
              ))}
            </ul>
          </Section>
        )}

        {steps.length > 0 && (
          <Section title="Before every check">
            <Steps steps={steps} />
            {startsOver && <p className="text-sm text-muted-foreground">All parts start over, without an alert.</p>}
          </Section>
        )}
        {steps.length === 0 && startsOver && <p className="text-sm text-muted-foreground">Nothing is done before a check any more. All parts start over, without an alert.</p>}

        {(page.preview || watch) && (
          <Button
            ref={chooseButton}
            type="button"
            variant="outline"
            disabled={page.loading}
            onClick={() => {
              if (page.preview) setChoosing(true);
              else loadPage(login, true);
            }}
            className="justify-self-start"
          >
            {again ? "Pick it again" : areas.length > 0 && areas.every((area) => area.suggested) ? "Choose myself" : "Choose parts"}
          </Button>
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
              {!login && alwaysBrowser && (
                <p className="text-sm text-muted-foreground">The page is always loaded in the browser, because of {needsScripts(steps) ? "what's done before every check" : "what you're watching"}.</p>
              )}
              {!login && !alwaysBrowser && <Choice label="How to load the page" name="loading" defaultValue={watch?.loading ?? "automatic"} options={LOADING} />}
              <SelectorField onAdd={(selector) => add({ selector, box: null, text: "", name: null, kind: null, ...EVERY_CHANGE }, false)} />
            </div>
          </details>

          <ProblemMessage />
          <Button type="submit" disabled={sending}>
            {watch ? "Save" : "Start watching"}
          </Button>
        </Form>
      </div>
      {choosing && page.preview && (
        <Chooser
          key={page.preview.id}
          preview={page.preview}
          live={page.live}
          signedIn={login !== null}
          getReady={getReady}
          watched={areas}
          again={again}
          message={aiMessage}
          onAdd={(chosen) => {
            if (!name) setName(page.preview!.title.slice(0, 100));
            add(chosen);
          }}
          onChange={change}
          onRemove={remove}
          onClose={() => {
            setChoosing(false);
            // What had the focus before may be gone.
            if (document.activeElement === document.body) chooseButton.current?.focus();
          }}
        />
      )}
    </>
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
  const usual = choicesFor(area.kind, area.text ?? "");
  const choices = usual.includes(area.rule) ? usual : [...usual, area.rule];
  return (
    <li className="grid gap-3 rounded-lg border bg-card p-3">
      <Field form={form} label="Name" value={area.name} onChange={(event) => onChange({ name: event.target.value })} maxLength={100} required />
      <p className="line-clamp-2 text-sm wrap-anywhere text-muted-foreground" dir="auto">
        {area.box ? `${area.box[2]} × ${area.box[3]} pixels on the page` : area.text || (area.suggested ? "Empty now" : (area.selector ?? "Everything on the page"))}
      </p>
      <RuleSelect form={form} choices={choices} kind={area.kind} value={area} onChange={({ rule, wanted, point }) => onChange({ rule, wanted, point })} />
      <div className="flex flex-wrap items-center justify-between gap-x-4">
        {area.rule === "gone" || area.box ? (
          <span />
        ) : (
          <Check label="May disappear" checked={area.may_disappear} onChange={(event) => onChange({ may_disappear: event.target.checked })} />
        )}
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
