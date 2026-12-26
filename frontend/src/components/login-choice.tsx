"use client";

import { useEffect, useId, useRef, useState } from "react";

import { Form, ProblemMessage, useSend } from "@/components/form";
import { LoginBrowser } from "@/components/login-browser/login-browser";
import { LoginFields } from "@/components/login-fields";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { SELECT } from "@/components/ui/select";
import { api } from "@/lib/api";
import type { Login } from "@/lib/types";

const ADD = "add";
const hostname = (url: string) => URL.parse(/^https?:/i.test(url) ? url : `https://${url}`)?.hostname ?? "";

type Props = {
  logins: Login[];
  value: string | null;
  url: string; // of the page to watch
  suggested: boolean; // the page seems to need one
  onChange: (login: string | null) => void;
};

/** Which login a watch uses. A new one can be added on the spot, without losing the rest of the form. */
export function LoginChoice({ logins, value, url, suggested, onChange }: Props) {
  const id = useId();
  const [added, setAdded] = useState<Login[]>([]);
  const [adding, setAdding] = useState(false);
  const [opened, setOpened] = useState<Login>();
  const { problem, sending, onSubmit } = useSend(async ({ name, sign_in_url }) => {
    setOpened(await api<Login>("/api/logins", { method: "POST", body: { name, sign_in_url } }));
  });

  const host = hostname(url);
  const isNear = (login: Login) => Number(host !== "" && hostname(login.sign_in_url) === host);
  const all = [...logins, ...added.filter((login) => !logins.some(({ id }) => id === login.id))];
  const sorted = all.toSorted((a, b) => isNear(b) - isNear(a));

  return (
    <div className="grid gap-3">
      {suggested && !value && (
        <p role="status" className="rounded-lg bg-accent px-3 py-2.5 text-sm">
          This page looks like it needs you to sign in. Choose a login, or add one.
        </p>
      )}
      <div className="grid gap-1.5">
        <Label htmlFor={id}>Login</Label>
        <select
          id={id}
          value={adding ? ADD : (value ?? "")}
          onChange={({ target }) => {
            setAdding(target.value === ADD);
            if (target.value !== ADD) onChange(target.value || null);
          }}
          className={SELECT}
        >
          <option value="">None</option>
          {sorted.map((login) => (
            <option key={login.id} value={login.id}>
              {login.name}
              {login.state !== "ready" && " (not signed in)"}
            </option>
          ))}
          <option value={ADD}>Add a login…</option>
        </select>
      </div>
      {adding && (
        <Form problem={problem} onSubmit={onSubmit} className="grid gap-4 rounded-lg border bg-card p-3">
          <LoginFields nameLabel="Name of the login" name={host} address={url} />
          <p className="text-sm text-muted-foreground">Your session is stored encrypted on your own server.</p>
          <ProblemMessage />
          <Button type="submit" variant="outline" disabled={sending}>
            Open the site
          </Button>
        </Form>
      )}
      {opened && (
        <OverEverything>
          <LoginBrowser
            login={opened}
            level={2}
            onSaved={() => {
              setAdded([...added, { ...opened, state: "ready" }]);
              setAdding(false);
              setOpened(undefined);
              onChange(opened.id);
            }}
            onClose={() => {
              // It's kept, and can be finished later under Logins.
              setAdded([...added, opened]);
              setAdding(false);
              setOpened(undefined);
            }}
          />
        </OverEverything>
      )}
    </div>
  );
}

function OverEverything({ children }: { children: React.ReactNode }) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => dialog.current?.showModal(), []);
  return (
    <dialog
      ref={dialog}
      aria-label="Sign in to a site"
      onCancel={(event) => event.preventDefault()} // Escape means something else in there
      className="m-0 h-dvh max-h-none w-screen max-w-none bg-background p-0 text-foreground"
    >
      {children}
    </dialog>
  );
}
