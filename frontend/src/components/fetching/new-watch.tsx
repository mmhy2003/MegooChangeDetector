"use client";

import { useState } from "react";

import { ApiForm } from "@/components/fetching/api-form";
import { WatchForm } from "@/components/watch-form";
import type { AiModel, Login } from "@/lib/types";

const KINDS = { page: "Web page", api: "API" };
type Kind = keyof typeof KINDS;

/** A new watch of a page or of an API. The address stays when the user changes their mind. */
export function NewWatch({ logins, models }: { logins: Login[]; models: AiModel[] }) {
  const [kind, setKind] = useState<Kind>("page");
  const [url, setUrl] = useState("");
  const [loads, setLoads] = useState(false); // at once, because the user has asked for that on the other side
  const switchTo = (kind: Kind, loads: boolean) => {
    setKind(kind);
    setLoads(loads);
  };
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-6">
      <fieldset className="mx-4 flex min-w-0 max-w-3xl rounded-lg border bg-card p-0.5 sm:mx-6 sm:justify-self-start">
        <legend className="sr-only">What to watch</legend>
        {(Object.keys(KINDS) as Kind[]).map((one) => (
          <label
            key={one}
            className="relative flex min-h-11 min-w-0 flex-1 cursor-pointer items-center justify-center rounded-md px-4 text-center text-sm font-medium whitespace-nowrap has-checked:bg-primary has-checked:text-primary-foreground has-focus-visible:outline-2 has-focus-visible:outline-offset-2"
          >
            <input type="radio" name="kind" checked={kind === one} onChange={() => switchTo(one, false)} className="absolute inset-0 cursor-pointer appearance-none rounded-md outline-none" />
            {KINDS[one]}
          </label>
        ))}
      </fieldset>
      {kind === "page" ? (
        <WatchForm logins={logins} models={models} firstUrl={url} onUrl={setUrl} loads={loads} onSwitch={() => switchTo("api", true)} />
      ) : (
        <ApiForm models={models} firstUrl={url} onUrl={setUrl} fetches={loads} onSwitch={() => switchTo("page", true)} />
      )}
    </div>
  );
}
