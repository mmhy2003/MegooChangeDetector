import type { Box, ChangePicture } from "@/lib/types";

const TALLEST = 480; // pixels. Of something wide, a little more than its width
const ABOVE = 40; // pixels above the first difference

type Props = { name: string; before: ChangePicture | null; after: ChangePicture | null; places: Box[] };

/** How a part looked before and after, with the places marked where that differs. */
export function Compared({ name, before, after, places }: Props) {
  const first = Math.min(...places.map(([, y]) => y));
  return (
    <section aria-label={name} className="@container grid min-w-0 gap-2">
      <h2 className="text-sm font-medium wrap-anywhere" dir="auto">
        {name}
      </h2>
      {before || after ? (
        <div className="grid gap-3 @min-[480px]:grid-cols-2">
          <Side name={name} side="before" picture={before} places={places} from={first} />
          <Side name={name} side="after" picture={after} places={places} from={first} />
        </div>
      ) : (
        <p className="text-sm text-muted-foreground">These pictures aren&apos;t kept any more.</p>
      )}
    </section>
  );
}

function Side({ name, side, picture, places, from }: { name: string; side: "before" | "after"; picture: ChangePicture | null; places: Box[]; from: number }) {
  if (!picture) return <p className="py-4 text-sm text-muted-foreground">There&apos;s no picture from {side} the change.</p>;
  const { id, width, height } = picture;
  const [top, shown] = partToShow(picture, from);
  return (
    <div className="grid min-w-0 content-start justify-items-start gap-1">
      <p className="text-sm text-muted-foreground">{side === "before" ? "Before" : "After"}</p>
      <a
        href={`/api/pictures/${id}`}
        target="_blank"
        rel="noopener"
        aria-label={`Open ${name} ${side} the change`}
        className="grid min-h-11 max-w-full min-w-11 place-items-center overflow-hidden rounded-lg border bg-white outline-offset-2 focus-visible:outline-2"
      >
        {/* It cuts out what's shown without a style, which the app's own rules forbid in a page. */}
        <svg role="img" aria-label={`${name} ${side} the change`} viewBox={`0 ${top} ${width} ${shown}`} width={width} className="h-auto max-w-full">
          <image href={`/api/pictures/${id}`} width={width} height={height} />
          {places.map(([x, y, wide, tall], i) => (
            <rect key={i} x={x} y={y} width={wide} height={tall} rx="4" fill="#FFB71B" fillOpacity="0.2" stroke="#0B4550" strokeWidth="3" vectorEffect="non-scaling-stroke" />
          ))}
        </svg>
      </a>
    </div>
  );
}

/** From where, and how much. A tall one starts a little above its first difference. */
function partToShow({ width, height }: ChangePicture, first: number): [number, number] {
  const shown = Math.min(height, Math.max(TALLEST, Math.round(width * 1.2)));
  const isInSight = !Number.isFinite(first) || first < shown / 2;
  return [isInSight ? 0 : Math.min(Math.max(0, first - ABOVE), height - shown), shown];
}
