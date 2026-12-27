import { MARK } from "@/components/mark";
import type { Part } from "@/lib/types";
import { cn } from "@/lib/utils";

/** What an area said before and after. Marked by more than colour: <del> and <ins>, and a line through. */
export function Difference({ name, parts, onlyNew }: { name: string; parts: Part[]; onlyNew: boolean }) {
  if (parts.length === 0) return null; // only a picture, which is shown below
  return (
    <section className="grid min-w-0 gap-2">
      <h2 className="text-sm font-medium wrap-anywhere" dir="auto">{name}</h2>
      <dl className="divide-y rounded-lg border bg-card">
        {!onlyNew && <Side title="Before" parts={parts.filter((part) => part.kind !== "added")} />}
        <Side title={onlyNew ? "New" : "After"} parts={parts.filter((part) => part.kind !== "removed")} />
      </dl>
    </section>
  );
}

function Side({ title, parts }: { title: string; parts: Part[] }) {
  return (
    <div className="grid gap-x-3 gap-y-0.5 p-3 lg:grid-cols-[4rem_minmax(0,1fr)]">
      <dt className="text-sm text-muted-foreground">{title}</dt>
      <dd className="min-w-0 wrap-anywhere whitespace-pre-line" dir="auto">
        {parts.length === 0 && <span className="text-muted-foreground">Nothing</span>}
        {parts.map((part, i) => {
          if (part.kind === "removed") return <del key={i} className={cn(MARK, "line-through")}>{part.text}</del>;
          if (part.kind === "added") return <ins key={i} className={cn(MARK, "no-underline")}>{part.text}</ins>;
          if (part.kind === "same") return <span key={i}>{part.text}</span>;
          return (
            <span key={i} className="my-1 block text-sm text-muted-foreground">
              … {part.text} that didn&apos;t change …
            </span>
          );
        })}
      </dd>
    </div>
  );
}
