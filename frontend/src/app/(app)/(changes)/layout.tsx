import Link from "next/link";

import { AlertNotices } from "@/app/(app)/(changes)/alert-notices";
import { ChangesPane } from "@/app/(app)/(changes)/changes-pane";
import { SignInLink } from "@/components/login-state";
import { ProblemPanel } from "@/components/problem-panel";
import { Button } from "@/components/ui/button";
import { getTimezone, requireSignedIn, serverApi } from "@/lib/server-api";
import type { AlertChannels, Attention, ChangeList } from "@/lib/types";

/** The list, with the open change next to it, or in place of it on a phone. */
export default async function ChangesLayout({ children }: LayoutProps<"/">) {
  await requireSignedIn();
  const [timezone, list, attention, channels] = await Promise.all([
    getTimezone(),
    serverApi<ChangeList>("/api/changes"),
    serverApi<Attention[]>("/api/attention"),
    serverApi<AlertChannels>("/api/alerts/channels"),
  ]);
  return (
    <ChangesPane
      list={list ?? { changes: [], older: null, unread: 0 }}
      timezone={timezone}
      now={new Date().toISOString()}
      attention={
        <>
          {channels && <AlertNotices channels={channels} />}
          {attention?.map(({ login, watch, problem }) =>
            login ? (
              <ProblemPanel key={login.id} problem={problem} about={login.name} timezone={timezone}>
                <SignInLink login={login.id} back="/" />
              </ProblemPanel>
            ) : (
              <ProblemPanel key={watch!.id} problem={problem} about={watch!.name} timezone={timezone}>
                <Button asChild variant="destructive">
                  <Link href={`/watches/${watch!.id}`}>See the watch</Link>
                </Button>
              </ProblemPanel>
            ),
          )}
        </>
      }
    >
      {children}
    </ChangesPane>
  );
}
