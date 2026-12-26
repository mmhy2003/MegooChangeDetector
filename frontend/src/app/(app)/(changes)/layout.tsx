import Link from "next/link";

import { ChangesPane } from "@/app/(app)/(changes)/changes-pane";
import { ProblemPanel } from "@/components/problem-panel";
import { Button } from "@/components/ui/button";
import { getTimezone, requireSignedIn, serverApi } from "@/lib/server-api";
import type { Attention, ChangeList } from "@/lib/types";

/** The list, with the open change next to it, or in place of it on a phone. */
export default async function ChangesLayout({ children }: LayoutProps<"/">) {
  await requireSignedIn();
  const [timezone, list, attention] = await Promise.all([
    getTimezone(),
    serverApi<ChangeList>("/api/changes"),
    serverApi<Attention[]>("/api/attention"),
  ]);
  return (
    <ChangesPane
      list={list ?? { changes: [], older: null, unread: 0 }}
      timezone={timezone}
      now={new Date().toISOString()}
      attention={attention?.map(({ watch, problem }) => (
        <ProblemPanel key={watch.id} problem={problem} about={watch.name} timezone={timezone}>
          <Button asChild variant="destructive">
            <Link href={`/watches/${watch.id}`}>See the watch</Link>
          </Button>
        </ProblemPanel>
      ))}
    >
      {children}
    </ChangesPane>
  );
}
