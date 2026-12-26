"use client";

import { Send } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { Channel } from "@/app/(app)/settings/alerts/channel";
import { Field, Form, FormError, ProblemMessage, useSend } from "@/components/form";
import { Button } from "@/components/ui/button";
import { useAction } from "@/components/use-action";
import { api } from "@/lib/api";
import type { AlertChannel, TelegramState } from "@/lib/types";

/** Connects the user's own bot, one step at a time. The bot's answers bring the next step by themselves. */
export function TelegramAlerts({ channel, telegram }: { channel: AlertChannel; telegram: TelegramState }) {
  return (
    <Channel title="Telegram" setting="telegram_on" label="Send to Telegram" channel={channel}>
      {telegram.state === "off" && <EnterToken />}
      {telegram.state === "waiting" && <PressStart telegram={telegram} />}
      {telegram.state === "asking" && <IsThisYou who={telegram.who!} />}
      {telegram.state === "linked" && <Connected bot={telegram.bot!} />}
    </Channel>
  );
}

function EnterToken() {
  const router = useRouter();
  const { problem, sending, onSubmit } = useSend(async ({ token }) => {
    await api("/api/telegram", { method: "PUT", body: { token } });
    router.refresh();
  });
  return (
    <>
      <div className="text-sm">
        Alerts come from a bot of your own, which only writes to you:
        <ol className="mt-2 list-decimal space-y-1 pl-5">
          <li>In Telegram, open @BotFather.</li>
          <li>
            Send it <code>/newbot</code>, and answer its two questions.
          </li>
          <li>Copy the token that it gives you, and paste it here.</li>
        </ol>
        <p className="mt-2 text-muted-foreground">Telegram can read what the bot sends. App alerts are encrypted all the way to your device.</p>
      </div>
      <Form problem={problem} onSubmit={onSubmit} className="grid gap-3">
        <Field
          label="Bot token"
          name="token"
          problems={["unknown_token"]}
          autoComplete="off"
          autoCapitalize="none"
          spellCheck={false}
          required
        />
        <ProblemMessage />
        <Button type="submit" variant="outline" disabled={sending}>
          Continue
        </Button>
      </Form>
    </>
  );
}

function PressStart({ telegram }: { telegram: TelegramState }) {
  return (
    <>
      <p className="text-sm">Open your bot, and tap Start. Then come back here. The link works for 15 minutes.</p>
      <Button asChild className="min-w-0">
        <a href={telegram.link!} target="_blank" rel="noopener noreferrer">
          <Send aria-hidden="true" />
          <span className="truncate">Open @{telegram.bot}</span>
        </a>
      </Button>
      <Disconnect label="Use another bot" />
    </>
  );
}

function IsThisYou({ who }: { who: string }) {
  const { busy, error, act } = useAction();
  const answer = (yes: boolean) => act(() => api("/api/telegram/confirm", { method: "POST", body: { yes } }));
  return (
    <>
      <div>
        <p className="font-medium">Is this you?</p>
        <p className="wrap-anywhere" dir="auto">
          {who}
        </p>
      </div>
      <div className="flex flex-wrap gap-2">
        <Button disabled={busy} onClick={() => answer(true)}>
          Yes, that&apos;s me
        </Button>
        <Button variant="outline" disabled={busy} onClick={() => answer(false)}>
          No
        </Button>
      </div>
      <FormError>{error}</FormError>
    </>
  );
}

function Connected({ bot }: { bot: string }) {
  const { busy, error, act } = useAction();
  const [sent, setSent] = useState(false);
  const test = async () => {
    setSent(false);
    setSent(await act(() => api("/api/telegram/test", { method: "POST" })));
  };
  return (
    <>
      <p className="font-medium wrap-anywhere">Connected to @{bot}</p>
      <div className="flex flex-wrap gap-2">
        <Button variant="outline" disabled={busy} onClick={test}>
          Send test
        </Button>
        <Disconnect label="Disconnect" />
      </div>
      <p role="status" className="text-sm empty:hidden">
        {sent && "Sent. It should arrive in a moment."}
      </p>
      <FormError>{error}</FormError>
    </>
  );
}

function Disconnect({ label }: { label: string }) {
  const { busy, error, act } = useAction();
  return (
    <>
      <Button variant="ghost" disabled={busy} onClick={() => act(() => api("/api/telegram", { method: "DELETE" }))}>
        {label}
      </Button>
      <FormError>{error}</FormError>
    </>
  );
}
