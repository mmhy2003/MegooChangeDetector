import { MARK } from "@/components/mark";
import { newPart } from "@/lib/description";

/** What changed in one sentence, with what's new marked. */
export function Described({ description, highlight }: { description: string; highlight: string | null }) {
  const [start, fresh, end] = newPart(description, highlight);
  return (
    <>
      {start}
      {fresh && <mark className={MARK}>{fresh}</mark>}
      {end}
    </>
  );
}
