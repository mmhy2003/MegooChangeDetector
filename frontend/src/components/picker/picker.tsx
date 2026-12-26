"use client";

import { Minus, Plus } from "lucide-react";
import { useEffect, useId, useLayoutEffect, useRef, useState, type MouseEvent } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { findText, larger, smaller, smallestAt, suggestName } from "@/lib/picking";
import type { Box, Preview } from "@/lib/types";

const ZOOMS = [0.35, 0.5, 0.75, 1];

export type Picked = { selector: string | null; text: string; name: string | null };

/** A picture of the page to tap on. `watched` are the selectors that are outlined already. */
export function Picker({ preview, watched, onPick }: { preview: Preview; watched: (string | null)[]; onPick: (picked: Picked) => void }) {
  const { elements } = preview;
  const [tapped, setTapped] = useState<number | null>(null);
  const [picked, setPicked] = useState<number | null>(null);
  const [search, setSearch] = useState("");
  const searchId = useId();
  const found = findText(elements, search);

  function choose(index: number | null) {
    setTapped(index);
    setPicked(index);
  }

  const outer = picked === null ? null : larger(elements, picked);
  const inner = picked === null || tapped === null ? null : smaller(elements, picked, tapped);

  return (
    <div className="grid min-w-0 gap-3">
      <PagePicture
        preview={preview}
        picked={picked === null ? null : elements[picked].box}
        watched={elements.filter((e) => watched.includes(e.selector)).map((e) => e.box)}
        onTap={(x, y) => choose(smallestAt(elements, x, y))}
      />
      {preview.shortened && (
        <p className="text-sm text-muted-foreground">
          This page is longer than shown. Use “Find text” for the rest.
        </p>
      )}
      {preview.text_shortened && (
        <p className="text-sm text-muted-foreground">
          This page is very long. If you watch the whole page, only the first 200,000 characters are compared.
        </p>
      )}

      <div className="rounded-lg border bg-card p-3">
        <p aria-live="polite" className="line-clamp-3 text-sm wrap-anywhere">
          {picked === null ? "Tap on what you want to watch." : `Selected: ${elements[picked].text.replaceAll("\n", " ")}`}
        </p>
        <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-4">
          <Button type="button" variant="outline" disabled={inner === null} onClick={() => setPicked(inner)}>
            Smaller
          </Button>
          <Button type="button" variant="outline" disabled={outer === null} onClick={() => setPicked(outer)}>
            Larger
          </Button>
          <Button
            type="button"
            variant="outline"
            onClick={() => {
              onPick({ selector: null, text: "", name: "Whole page" });
              choose(null);
            }}
          >
            Whole page
          </Button>
          <Button
            type="button"
            disabled={picked === null}
            onClick={() => {
              const { selector, text } = elements[picked!];
              onPick({ selector, text, name: suggestName(elements, picked!) });
              choose(null);
              setSearch("");
            }}
          >
            Watch this
          </Button>
        </div>
      </div>

      <div className="grid gap-1.5">
        <Label htmlFor={searchId}>Find text on the page</Label>
        <Input id={searchId} type="search" value={search} onChange={(event) => setSearch(event.target.value)} autoComplete="off" />
        {search.trim() && found.length === 0 && <p className="text-sm text-muted-foreground">That isn&apos;t on the page.</p>}
        {found.length > 0 && (
          <ul className="max-h-64 overflow-y-auto rounded-lg border bg-card">
            {found.map((index) => (
              <li key={index} className="border-b last:border-b-0">
                <button
                  type="button"
                  aria-pressed={picked === index}
                  onClick={() => choose(index)}
                  className="min-h-11 w-full px-3 py-2 text-left text-sm wrap-anywhere outline-offset-[-2px] hover:bg-accent focus-visible:outline-2 aria-pressed:bg-accent aria-pressed:font-semibold"
                >
                  <span className="line-clamp-2" dir="auto">
                    {elements[index].text}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}

function PagePicture({ preview, picked, watched, onTap }: { preview: Preview; picked: Box | null; watched: Box[]; onTap: (x: number, y: number) => void }) {
  const frame = useRef<HTMLDivElement>(null);
  const [frameWidth, setFrameWidth] = useState(0);
  const [zoom, setZoom] = useState<number | null>(null); // null: as wide as the frame
  const fit = Math.min(1, frameWidth / preview.width);
  const scale = Math.max(zoom ?? fit, fit);
  const next = ZOOMS.find((z) => z > scale + 0.01);
  const previous = [fit, ...ZOOMS].findLast((z) => z >= fit && z < scale - 0.01);

  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => setFrameWidth(entry.contentRect.width));
    observer.observe(frame.current!);
    return () => observer.disconnect();
  }, []);

  // Keeps what's in the middle in the middle.
  const lastScale = useRef(scale);
  useLayoutEffect(() => {
    const box = frame.current!;
    const ratio = lastScale.current ? scale / lastScale.current : 1;
    lastScale.current = scale;
    box.scrollLeft = (box.scrollLeft + box.clientWidth / 2) * ratio - box.clientWidth / 2;
    box.scrollTop = (box.scrollTop + box.clientHeight / 2) * ratio - box.clientHeight / 2;
  }, [scale]);

  // Something found by its text can be far away.
  useEffect(() => {
    if (!picked) return;
    const box = frame.current!;
    const [x, y, width, height] = picked.map((n) => n * scale);
    const isVisible = y >= box.scrollTop && y + height <= box.scrollTop + box.clientHeight;
    if (!isVisible) box.scrollTop = y - box.clientHeight / 3;
    if (x < box.scrollLeft || x + width > box.scrollLeft + box.clientWidth) box.scrollLeft = x - 20;
  }, [picked, scale]);

  function tap(event: MouseEvent<HTMLElement>) {
    const box = event.currentTarget.getBoundingClientRect();
    onTap((event.clientX - box.left) / scale, (event.clientY - box.top) / scale);
  }

  const outline = (box: Box) => {
    const [left, top, width, height] = box.map((n) => n * scale);
    return { left, top, width, height };
  };

  return (
    // min-w-0: or it would stay as wide as the picture when the phone is folded.
    <div className="relative min-w-0">
      <div
        ref={frame}
        role="group"
        aria-label="Picture of the page"
        tabIndex={0}
        className="max-h-[60dvh] overflow-auto rounded-lg border bg-white outline-offset-2 focus-visible:outline-2"
      >
        <div
          className="relative cursor-crosshair"
          style={{ width: preview.width * scale, height: preview.height * scale }}
          onClick={tap}
          // So that tests know where to tap.
          data-elements={"megooTesting" in window ? JSON.stringify(preview.elements.map(({ text, box }) => ({ text, box }))) : undefined}
        >
          {/* eslint-disable-next-line @next/next/no-img-element -- it's private, and has its right size already */}
          <img src={`/api/pictures/${preview.picture_id}`} alt="The page" className="size-full select-none" draggable={false} />
          {watched.map((box, i) => (
            <div key={i} className="pointer-events-none absolute rounded-sm border-2 border-[#0B4550]" style={outline(box)} />
          ))}
          {picked && (
            <div
              className="pointer-events-none absolute rounded-sm bg-[#FFB71B]/30 outline-3 outline-[#0B4550]"
              style={outline(picked)}
            />
          )}
        </div>
      </div>
      <div className="absolute right-3 bottom-3 flex gap-1 rounded-lg border bg-card p-1 shadow-md">
        <ZoomButton label="Zoom out" disabled={previous === undefined} onClick={() => setZoom(previous!)} icon={Minus} />
        <ZoomButton label="Zoom in" disabled={next === undefined} onClick={() => setZoom(next!)} icon={Plus} />
      </div>
    </div>
  );
}

function ZoomButton({ label, icon: Icon, ...props }: { label: string; icon: typeof Plus; disabled: boolean; onClick: () => void }) {
  return (
    <Button type="button" variant="ghost" size="icon" aria-label={label} {...props}>
      <Icon className="size-5" aria-hidden="true" />
    </Button>
  );
}
