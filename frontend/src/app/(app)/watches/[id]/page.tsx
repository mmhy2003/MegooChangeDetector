import { ExternalLink, Pencil } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";

import { WatchActions } from "@/app/(app)/watches/[id]/watch-actions";
import { Picture } from "@/components/fetching/picture";
import { Player, Players } from "@/components/fetching/player";
import { SignInLink } from "@/components/login-state";
import { PageHeader } from "@/components/page-header";
import { ProblemPanel } from "@/components/problem-panel";
import { Steps } from "@/components/steps";
import { Button } from "@/components/ui/button";
import { everyText, when } from "@/lib/dates";
import { getClock, requireSignedIn, serverApi, serverApiOnce, titleOf } from "@/lib/server-api";
import { isPicture, sentence } from "@/lib/rules";
import type { AiModel, Area, ChangeList, Clock, Watch } from "@/lib/types";

export async function generateMetadata({ params }: PageProps<"/watches/[id]">): Promise<Metadata> {
  return titleOf<Watch>(`/api/watches/${encodeURIComponent((await params).id)}`, ({ name }) => name, "Watch");
}

const LONG = 600; // characters

export default async function WatchPage({ params }: PageProps<"/watches/[id]">) {
  await requireSignedIn();
  const id = encodeURIComponent((await params).id);
  const [clock, watch, history, models] = await Promise.all([
    getClock(),
    serverApiOnce<Watch>(`/api/watches/${id}`),
    serverApi<ChangeList>(`/api/changes?watch=${id}`),
    serverApi<AiModel[]>("/api/ai/models"),
  ]);
  if (!watch) notFound();
  const hasAi = !watch.ai_off && !!models?.some((model) => model.state === "ready" && (watch.ai_model_id ? model.id === watch.ai_model_id : model.is_default));
  const missing = watch.areas.filter((area) => watch.missing_areas.includes(area.id));

  return (
    <>
      <PageHeader title={watch.name} back="/watches" />
      <div className="grid max-w-3xl gap-6 px-4 pb-8 sm:px-6">
        {watch.problem && (
          <ProblemPanel problem={watch.problem} clock={clock}>
            {watch.kind === "api"
              ? missing.map((area) => (
                  <Button key={area.id} asChild variant="destructive" className="mt-2 mr-2 h-auto min-w-0 whitespace-normal">
                    <Link href={`/watches/${watch.id}/edit?pick=${area.id}`} className="wrap-anywhere">
                      {missing.length === 1 ? "Choose it again" : `Choose “${area.name}” again`}
                    </Link>
                  </Button>
                ))
              : missing.map((area) => (
                  <div key={area.id} className="mt-2 flex flex-wrap gap-2">
                    {hasAi && !area.box && (
                      <Button asChild variant="destructive" className="h-auto min-w-0 whitespace-normal">
                        <Link href={`/watches/${watch.id}/edit?pick=${area.id}&find`} className="wrap-anywhere">
                          {missing.length === 1 ? "Find it again" : `Find “${area.name}” again`}
                        </Link>
                      </Button>
                    )}
                    <Button asChild variant={hasAi && !area.box ? "outline" : "destructive"} className="h-auto min-w-0 whitespace-normal">
                      <Link href={`/watches/${watch.id}/edit?pick=${area.id}`} className="wrap-anywhere">
                        {hasAi && !area.box ? "Pick it myself" : missing.length === 1 ? "Pick it again" : `Pick “${area.name}” again`}
                      </Link>
                    </Button>
                  </div>
                ))}
            {watch.problem.code === "another_shape" && (
              <Button asChild variant="destructive" className="mt-2">
                <Link href={`/watches/${watch.id}/edit?choose`}>Choose it again</Link>
              </Button>
            )}
            {["step_failed", "part_covered", "part_moves"].includes(watch.problem.code) && (
              <Button asChild variant="destructive" className="mt-2">
                <Link href={`/watches/${watch.id}/edit?ready`}>Get it ready again</Link>
              </Button>
            )}
            {watch.problem.code === "cloudflare_blocked" && watch.login && (
              <>
                <p className="mb-2 text-sm">Passing the check yourself while signing in can help.</p>
                <SignInLink login={watch.login.id} back={`/watches/${watch.id}`}>
                  Sign in again
                </SignInLink>
              </>
            )}
          </ProblemPanel>
        )}

        {watch.login && watch.login.state !== "ready" && (
          <div className="grid gap-1 rounded-xl bg-attention-surface p-3 text-attention-surface-foreground">
            <p className="font-semibold wrap-anywhere">Waits for you to sign in to {watch.login.name}</p>
            <div className="mt-2 grid sm:justify-items-start">
              <SignInLink login={watch.login.id} back={`/watches/${watch.id}`} />
            </div>
          </div>
        )}

        <Players>
          <dl className="grid grid-cols-[minmax(0,1fr)] gap-2">
            {watch.areas.map((area) =>
              area.show_as === "text" ? <AreaText key={area.id} area={area} isValue={watch.kind === "api"} /> : <AreaMedia key={area.id} area={area} watch={watch} />,
            )}
          </dl>
        </Players>

        {watch.steps.length > 0 && (
          <section className="grid gap-2">
            <h2 className="font-semibold">Before every check</h2>
            <Steps steps={watch.steps} used={watch.steps.map((_, i) => (watch.steps_used[i] ? when(watch.steps_used[i], clock) : null))} />
          </section>
        )}

        <div className="grid gap-1 text-sm text-muted-foreground">
          {watch.wish && (
            <p className="wrap-anywhere">
              What matters to you: <span dir="auto">{watch.wish}</span>
              {!hasAi && " (AI is off, so you hear about every change)"}
            </p>
          )}
          {watch.shortened && <p>Only the first 200,000 characters are compared.</p>}
          <p>{checkedText(watch, clock)}</p>
          <p>Checks {everyText(watch, clock)}.</p>
          {watch.kind === "api" && <p>Fetched directly, without the browser.{watch.request?.method === "POST" && " Asks with POST."}</p>}
          {watch.by_flaresolverr && <p>Read with FlareSolverr.</p>}
          {watch.login && (
            <p className="wrap-anywhere">
              Signs in with{" "}
              <Link href={`/logins/${watch.login.id}`} className="underline underline-offset-4">
                {watch.login.name}
              </Link>
              .
            </p>
          )}
          {watch.tags.length > 0 && <p className="wrap-anywhere">Tags: {watch.tags.join(", ")}</p>}
        </div>

        <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
          <WatchActions watch={watch} />
          <Button asChild variant="outline">
            <Link href={`/watches/${watch.id}/edit`}>
              <Pencil aria-hidden="true" />
              Edit
            </Link>
          </Button>
          {watch.can_be_opened && (
            <Button asChild variant="outline">
              <a href={watch.url} target="_blank" rel="noopener noreferrer">
                <ExternalLink aria-hidden="true" />
                {watch.kind === "api" ? "Open address" : "Open page"}
              </a>
            </Button>
          )}
        </div>

        <section className="grid gap-2">
          <h2 className="font-semibold">Changes</h2>
          {history?.changes.length ? (
            <ul className="divide-y rounded-lg border bg-card">
              {history.changes.map((change) => (
                <li key={change.id}>
                  <Link
                    href={`/changes/${change.id}`}
                    className="grid min-h-11 content-center px-3 py-2 outline-offset-[-2px] hover:bg-accent focus-visible:outline-2"
                  >
                    <span className="line-clamp-2 wrap-anywhere" dir="auto">
                      {change.description}
                    </span>
                    <span className="text-sm text-muted-foreground">
                      Found {when(change.found_at, clock)}
                      {change.verdict === "ignored" && ", ignored"}
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-muted-foreground">Nothing has changed since you started watching.</p>
          )}
        </section>
      </div>
    </>
  );
}

function checkedText(watch: Watch, clock: Clock): string {
  if (watch.paused) return "This watch is paused.";
  if (watch.checking) return "Checking now…";
  if (watch.login && watch.login.state !== "ready") return "It goes on when you've signed in.";
  if (!watch.last_checked_at) return "It will be checked in a moment.";
  const checked = `Checked ${when(watch.last_checked_at, clock)}.`;
  return watch.next_check_at ? `${checked} Next check ${when(watch.next_check_at, clock)}.` : checked;
}

function AreaText({ area, isValue }: { area: Area; isValue: boolean }) {
  const { name, now: text } = area;
  const isLong = text !== null && text.length > LONG;
  return (
    <div className="min-w-0 rounded-lg border bg-card p-3">
      <dt className="text-sm wrap-anywhere text-muted-foreground" dir="auto">
        {name}
      </dt>
      <dd className="wrap-anywhere whitespace-pre-line" dir="auto">
        {isPicture(area) ? (
          area.picture_id ? (
            <a href={`/api/pictures/${area.picture_id}`} target="_blank" rel="noopener" className="my-1 block w-fit max-w-full overflow-hidden rounded-md border bg-white outline-offset-2 focus-visible:outline-2">
              {/* eslint-disable-next-line @next/next/no-img-element -- it's private, and has its right size already */}
              <img src={`/api/pictures/${area.picture_id}`} alt={`${name}, as it was last`} className="h-auto max-h-40 min-h-11 w-auto max-w-full min-w-11 object-cover object-top" />
            </a>
          ) : (
            "No picture yet."
          )
        ) : text === null ? (
          "Reading it for the first time…"
        ) : text === "" ? (
          <span className="text-muted-foreground">Empty now</span>
        ) : isLong ? (
          <details className="group">
            <summary className="min-h-11 cursor-pointer list-none rounded-sm outline-offset-2 focus-visible:outline-2">
              <span className="group-open:hidden">{text.slice(0, LONG)}… </span>
              <span className="font-medium underline underline-offset-4">
                <span className="group-open:hidden">Show all</span>
                <span className="hidden group-open:inline">Show less</span>
              </span>
            </summary>
            {text}
          </details>
        ) : (
          <span className="font-semibold">{text}</span>
        )}
      </dd>
      <dd className="mt-1 text-sm wrap-anywhere text-muted-foreground">Tells you when {sentence(area, isValue ? "value" : area.selector === null && !area.box ? "page" : null)}</dd>
    </div>
  );
}

/** A picture, a video or a sound of an API. */
function AreaMedia({ area, watch }: { area: Area; watch: Watch }) {
  const { id, name, show_as: type, address, picture_id: picture } = area;
  return (
    <div className="grid min-w-0 grid-cols-[minmax(0,1fr)] gap-1 rounded-lg border bg-card p-3">
      <dt className="text-sm wrap-anywhere text-muted-foreground" dir="auto">
        {name}
      </dt>
      <dd>
        {area.text === null ? (
          "Reading it for the first time…"
        ) : !address ? (
          <span className="text-muted-foreground">Empty now</span>
        ) : type !== "picture" ? (
          <Player id={id} name={name} type={type === "sound" ? "sound" : "video"} watch={watch.id} paused={watch.paused} checked={watch.last_checked_at} />
        ) : picture ? (
          <a href={`/api/pictures/${picture}`} target="_blank" rel="noopener" className="block w-fit max-w-full rounded-md outline-offset-2 focus-visible:outline-2">
            <Picture src={`/api/pictures/${picture}`} alt={`${name}, as it was last`} className="max-h-80" />
          </a>
        ) : (
          "No picture yet."
        )}
      </dd>
      <dd className="text-sm wrap-anywhere text-muted-foreground">Tells you when {sentence(area, "value")}</dd>
      {address && (
        <dd className="text-sm">
          <details>
            <summary className="flex min-h-11 w-fit cursor-pointer items-center rounded-sm underline underline-offset-4 outline-offset-2 focus-visible:outline-2">Show the address</summary>
            <p className="pb-1 wrap-anywhere">
              <a href={address} target="_blank" rel="noopener noreferrer" className="underline underline-offset-4 outline-offset-2 focus-visible:outline-2" dir="ltr">
                {address}
              </a>
            </p>
          </details>
        </dd>
      )}
    </div>
  );
}
