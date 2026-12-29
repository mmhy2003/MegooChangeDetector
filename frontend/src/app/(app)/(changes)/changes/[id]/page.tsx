import { ExternalLink } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";

import { MarkRead } from "@/app/(app)/(changes)/changes/[id]/mark-read";
import { ChangePictures } from "@/app/(app)/(changes)/changes/[id]/change-pictures";
import { Decision } from "@/app/(app)/(changes)/changes/[id]/decision";
import { Compared } from "@/components/compared";
import { Described } from "@/components/described";
import { Difference } from "@/components/difference";
import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { when } from "@/lib/dates";
import { getClock, requireSignedIn, serverApiOnce, titleOf } from "@/lib/server-api";
import type { Change } from "@/lib/types";

export async function generateMetadata({ params }: PageProps<"/changes/[id]">): Promise<Metadata> {
  return titleOf<Change>(`/api/changes/${encodeURIComponent((await params).id)}`, ({ description }) => description, "Change");
}

export default async function ChangePage({ params }: PageProps<"/changes/[id]">) {
  await requireSignedIn();
  const { id } = await params;
  const [clock, change] = await Promise.all([
    getClock(),
    serverApiOnce<Change>(`/api/changes/${encodeURIComponent(id)}`),
  ]);
  if (!change) notFound();
  const areas = change.texts.flatMap((text) => (text.area_id ? [text.area_id] : []));
  return (
    <article>
      <MarkRead id={change.id} read={change.read} />
      <PageHeader title={<Described {...change} />} back="/" backOnlyOnPhones />
      <div className="grid gap-5 px-4 pb-8 sm:px-6">
        <p className="text-sm wrap-anywhere text-muted-foreground">
          <Link href={`/watches/${change.watch.id}`} className="font-medium text-foreground underline underline-offset-4">
            {change.watch.name}
          </Link>
          , found {when(change.found_at, clock)}
          {change.delivery === "failed" && (
            <>
              {" · "}
              <span className="font-medium text-attention">Not delivered</span>
            </>
          )}
        </p>
        {change.texts.map((text, i) =>
          text.is_picture ? (
            <Compared key={i} name={text.name} before={text.before_picture} after={text.after_picture} places={text.places} />
          ) : (
            <Difference key={i} name={text.name} parts={text.parts} onlyNew={text.only_new} />
          ),
        )}
        <Decision key={change.id} change={change} />
        {change.kind === "page" && <ChangePictures before={change.before_picture} after={change.after_picture} areas={areas} />}
        {change.url && (
          <Button asChild>
            <a href={change.url} target="_blank" rel="noopener noreferrer">
              <ExternalLink aria-hidden="true" />
              {change.kind === "page" ? "Open page" : "Open address"}
            </a>
          </Button>
        )}
      </div>
    </article>
  );
}
