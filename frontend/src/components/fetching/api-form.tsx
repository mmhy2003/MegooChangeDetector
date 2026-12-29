"use client";

import { useRouter } from "next/navigation";
import { useCallback, useEffect, useId, useRef, useState } from "react";

import { RequestOptions } from "@/components/fetching/request-options";
import { useFetch } from "@/components/fetching/use-fetch";
import { ValueChooser } from "@/components/fetching/value-chooser";
import { ValueItem, type EditedValue } from "@/components/fetching/value-item";
import { Form, FormError, ProblemMessage, useSend } from "@/components/form";
import { MoreOptions, optionsFrom } from "@/components/more-options";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { WishField } from "@/components/wish-field";
import { at, isList, keyOf, kindOf, nameFor, pathTo, placeOf, rulesFor, wordsIn } from "@/lib/answer";
import { api } from "@/lib/api";
import { isAddress, nameIn, rulesForMedia, suggest } from "@/lib/media";
import { isUnencrypted, newPair, requestFrom, sameSite, secretParams, toSend } from "@/lib/request";
import { pointOf } from "@/lib/rules";
import type { AiModel, Answer, Area, PageElement, Place, ShowAs, Watch } from "@/lib/types";

const newKey = () => crypto.getRandomValues(new Uint32Array(2)).join("-");
// What the request options may solve.
const ABOUT_REQUEST = ["api_refused", "api_not_accepted", "key_unreadable", "secret_missing", "header_not_allowed", "unusable_header", "too_many_values", "too_long_to_send", "password_in_address"];

/** What is known about a value from where it is. */
function chosenAt(answer: Answer, place: Place) {
  const value = at(answer, place);
  const isText = typeof value === "object" && value !== null && "t" in value;
  return {
    path: pathTo(answer, place),
    new_by: isList(value) && value.l.length > 0 ? (value.ids[0] ?? "") : null,
    point: isText ? pointOf({ number: value.number, text: value.t } as PageElement) : null,
    text: wordsIn(value) || null,
    address: null,
    picture_id: null,
  };
}

type Props = {
  models: AiModel[];
  watch?: Watch;
  firstUrl?: string;
  onUrl?: (url: string) => void;
  fetches?: boolean; // at once
  pickAgain?: Area; // can't be found any more
  onSwitch?: () => void; // to a web page
};

/** Creates a watch of an API, or edits the one it's given. */
export function ApiForm({ models, watch, firstUrl = "", onUrl, fetches = false, pickAgain, onSwitch }: Props) {
  const router = useRouter();
  const urlId = useId();
  const formId = useId();
  const [url, setUrl] = useState(watch?.url ?? firstUrl);
  const [request, setRequest] = useState(() => requestFrom(watch?.request ?? null));
  const [showsRequest, setShowsRequest] = useState(false);
  const [name, setName] = useState(watch?.name ?? "");
  const [values, setValues] = useState<EditedValue[]>(() => (watch?.areas ?? []).map((area) => ({ ...area, key: area.id, path: area.path ?? [] })));
  const [again, setAgain] = useState(pickAgain?.id);
  const [wish, setWish] = useState(watch?.wish ?? "");
  const [ai, setAi] = useState(watch?.ai_off ? "off" : (watch?.ai_model_id ?? ""));
  const [unsaved, setUnsaved] = useState(false);
  const [choosing, setChoosing] = useState(false);
  const chooseButton = useRef<HTMLButtonElement>(null);
  const { fetched, loading, problem: failure, load } = useFetch(
    () => setChoosing(true),
    useCallback((code: string) => ABOUT_REQUEST.includes(code) && setShowsRequest(true), []),
  );
  const model = ai === "off" ? undefined : models.find((model) => (ai ? model.id === ai : model.is_default));

  const { problem, sending, onSubmit } = useSend(async (fields, form) => {
    const body = {
      kind: "api",
      url,
      name,
      request: toSend(request),
      look_id: fetched?.id ?? null,
      areas: values.map(({ id, name, path, new_by, show_as, may_disappear, rule, wanted, point }) => ({ id, name, selector: null, path, new_by, show_as, may_disappear, rule, wanted, point })),
      ...optionsFrom(fields, form),
      wish,
      ai_off: ai === "off",
      ai_model_id: ai === "off" ? null : ai || null,
    };
    const saved = await api<Watch>(watch ? `/api/watches/${watch.id}` : "/api/watches", { method: watch ? "PATCH" : "POST", body });
    setUnsaved(false);
    router.push(`/watches/${saved.id}`);
    router.refresh();
  });

  const start = () => void load(url, request, watch?.id);
  const hasStarted = useRef(false); // news draws this screen again
  useEffect(() => {
    if (!(fetches || pickAgain) || !url || hasStarted.current) return;
    hasStarted.current = true;
    start();
  });

  function changeUrl(url: string) {
    setUrl(url);
    onUrl?.(url);
  }

  function change(key: string, changed: Partial<EditedValue>) {
    setUnsaved(true);
    setValues((values) => values.map((value) => (value.key === key ? { ...value, ...changed } : value)));
  }

  function toggle(place: Place) {
    const answer = fetched!.answer;
    setUnsaved(true);
    const found = chosenAt(answer, place);
    const text = wordsIn(at(answer, place));
    const rulesOf = (type: ShowAs) => (type === "text" ? rulesFor(kindOf(at(answer, place))) : rulesForMedia(type));
    if (again) {
      setValues((values) =>
        values.map((value) => {
          if (value.id !== again) return value;
          const show_as = isAddress(text) ? value.show_as : "text";
          const fits = rulesOf(show_as).some(({ rule }) => rule === value.rule);
          return { ...value, ...found, show_as, ...(!fits && rulesOf(show_as)[0]) };
        }),
      );
      setAgain(undefined);
      return;
    }
    setValues((values) => {
      const isSame = (value: EditedValue) => {
        const other = placeOf(answer, value.path);
        return other !== null && keyOf(other) === keyOf(place);
      };
      if (values.some(isSame)) return values.filter((value) => !isSame(value));
      const show_as = suggest(text, nameIn(found.path));
      return [...values, { ...rulesOf(show_as)[0], ...found, show_as, key: newKey(), name: nameFor(found.path), may_disappear: false }];
    });
  }

  const secret = secretParams(url);
  const isElsewhere = watch !== undefined && !sameSite(watch.url, url);
  const hasSecrets = request.headers.length + request.params.length > 0;
  const lost = values.find((value) => value.id !== undefined && value.id === again);

  return (
    <>
      <div className="grid max-w-3xl grid-cols-[minmax(0,1fr)] gap-6 px-4 pb-8 sm:px-6" data-unsaved={unsaved || undefined} onChange={() => setUnsaved(true)}>
        {/* A form of its own, so that Enter fetches. */}
        <form
          className="grid grid-cols-[minmax(0,1fr)] gap-4"
          onSubmit={(event) => {
            event.preventDefault();
            if (!loading) start();
          }}
        >
          <div className="grid gap-1.5">
            <Label htmlFor={urlId}>Address</Label>
            <div className="flex flex-col gap-2 sm:flex-row">
              <Input
                id={urlId}
                value={url}
                onChange={(event) => changeUrl(event.target.value)}
                placeholder="api.example.com/orders"
                inputMode="url"
                autoCapitalize="none"
                autoComplete="off"
                spellCheck={false}
                required
                aria-invalid={failure ? true : undefined}
              />
              <Button type="submit" disabled={loading} variant={fetched ? "outline" : "default"}>
                Fetch
              </Button>
            </div>
          </div>
          {secret.found.map(({ name }) => (
            <Notice
              key={name}
              action={`Move ${name} to the hidden values`}
              onAction={() => {
                changeUrl(secret.url);
                setRequest({ ...request, params: [...request.params, ...secret.found.map(({ name, value }) => newPair(name, value))] });
                setShowsRequest(true);
              }}
            >
              “{name}” looks like a key. In the address, everybody who sees this watch can read it.
            </Notice>
          )).slice(0, 1)}
          {isElsewhere && [...request.headers, ...request.params].some(({ isSaved }) => isSaved) && (
            <p className="text-sm text-muted-foreground">This is another site, so enter the values of the headers and parameters again.</p>
          )}
          {isUnencrypted(url) && hasSecrets && <p className="text-sm text-muted-foreground">This connection isn&apos;t encrypted. Others on the way can read the key.</p>}
          <RequestOptions value={request} onChange={setRequest} isOpen={showsRequest} onOpen={setShowsRequest} />
          <p role="status" className="text-sm text-muted-foreground empty:hidden">
            {loading && "Fetching…"}
          </p>
          {failure?.isPage && onSwitch ? (
            <Notice action="Switch to Web page" onAction={onSwitch}>
              This is a web page.
            </Notice>
          ) : (
            <FormError>{failure?.message}</FormError>
          )}
          {failure?.said && !failure.isPage && (
            <div className="grid gap-1.5">
              <p className="text-sm font-medium">What the API said</p>
              <pre tabIndex={0} aria-label="What the API said" dir="auto" className="max-h-48 overflow-y-auto rounded-lg border bg-card p-3 font-mono text-sm wrap-anywhere whitespace-pre-wrap outline-offset-2 focus-visible:outline-2">
                {failure.said}
              </pre>
            </div>
          )}
        </form>

        {values.length > 0 && (
          <section className="grid min-w-0 grid-cols-[minmax(0,1fr)] gap-2">
            <h2 className="font-semibold">What you&apos;re watching</h2>
            <ul aria-label="What you're watching" className="grid grid-cols-[minmax(0,1fr)] gap-3">
              {values.map((value) => (
                <ValueItem
                  key={value.key}
                  form={formId}
                  answer={fetched?.answer}
                  lookId={fetched?.id}
                  value={value}
                  onChange={(changed) => change(value.key, changed)}
                  onRemove={() => {
                    setUnsaved(true);
                    setValues((values) => values.filter((other) => other.key !== value.key));
                  }}
                />
              ))}
            </ul>
          </section>
        )}
        {(fetched || watch) && (
          <Button ref={chooseButton} type="button" variant="outline" disabled={loading} onClick={() => (fetched ? setChoosing(true) : start())} className="justify-self-start">
            {lost ? "Choose it again" : "Choose values"}
          </Button>
        )}

        <WishField models={models} isOff={ai === "off"} canAsk={model?.state === "ready"} value={wish} onChange={setWish} />
        <Form id={formId} problem={problem} onSubmit={onSubmit} className="grid gap-6">
          <MoreOptions watch={watch} models={models} ai={ai} onAi={setAi} name={name} onName={setName} hint="The name of the site if you leave it empty." />
          <ProblemMessage />
          <Button type="submit" disabled={sending}>
            {watch ? "Save" : "Start watching"}
          </Button>
        </Form>
      </div>
      {choosing && fetched && (
        <ValueChooser
          answer={fetched.answer}
          paths={lost ? [] : values.map(({ path }) => path)}
          again={lost?.name}
          onToggle={toggle}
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

function Notice({ action, onAction, children }: { action: string; onAction: () => void; children: React.ReactNode }) {
  return (
    <div role="status" className="grid gap-2 rounded-lg border bg-card p-3 text-sm sm:justify-items-start">
      <p className="wrap-anywhere">{children}</p>
      <Button type="button" variant="outline" className="h-auto min-w-0 wrap-anywhere whitespace-normal" onClick={onAction}>
        {action}
      </Button>
    </div>
  );
}
