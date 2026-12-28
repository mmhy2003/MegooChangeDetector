import { Minus, Plus } from "lucide-react";
import { useEffect, useLayoutEffect, useRef, useState, type MouseEvent } from "react";

import { DrawnBox, useDragging } from "@/components/chooser/box";
import { Button } from "@/components/ui/button";
import { drawn, startingBox, type Point } from "@/lib/box";
import { smallestAt } from "@/lib/picking";
import type { Box, Preview } from "@/lib/types";

const ZOOMS = [0.35, 0.5, 0.75, 1];

type Props = {
  preview: Preview;
  picked: Box | null;
  watched: Box[]; // outlined, because they've been chosen already
  likely: Box[]; // outlined a little, to show what can be tapped
  onTap: (index: number | null, x: number, y: number) => void;
  tapping?: { x: number; y: number }; // something is being done there
  isTool?: boolean; // taps are for the page itself, and nothing is selected
  isDrawing?: boolean; // a box. The first one appears by itself
  box?: Box | null;
  onBox?: (box: Box) => void;
};

const nobody = () => {};
/** A click next to the box moves the mouse a little as well, and isn't meant to draw another one. */
const isClick = ([x, y]: Point, [atX, atY]: Point) => Math.hypot(atX - x, atY - y) < 10;

/** A picture of the page to tap on. It fills its place, and can be zoomed. */
export function PagePicture({ preview, picked, watched, likely, onTap, tapping, isTool = false, isDrawing = false, box = null, onBox = nobody }: Props) {
  const frame = useRef<HTMLDivElement>(null);
  const surface = useRef<HTMLDivElement>(null);
  const [frameWidth, setFrameWidth] = useState(0);
  const [zoom, setZoom] = useState<number | null>(null); // null: as wide as the frame
  const [hovered, setHovered] = useState<number | null>(null); // by a mouse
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

  const dragging = useDragging(frame, surface, scale, onBox);
  const needsBox = isDrawing && box === null && frameWidth > 0;
  useEffect(() => {
    if (!needsBox) return;
    const { scrollLeft, scrollTop, clientWidth, clientHeight } = frame.current!;
    const seen = [scrollLeft, scrollTop, clientWidth, clientHeight].map((n) => n / scale) as Box;
    seen[3] = Math.min(seen[3], preview.height - seen[1]);
    onBox(startingBox(seen, preview));
  }, [needsBox, scale, preview, onBox]);
  // With the keys or the fields, it can be moved out of sight.
  useEffect(() => {
    if (!box || !isDrawing) return;
    const { scrollLeft, scrollTop, clientWidth, clientHeight } = frame.current!;
    const [x, y, width, height] = box.map((n) => n * scale);
    if (y > scrollTop + clientHeight || y + height < scrollTop) frame.current!.scrollTop = y - clientHeight / 3;
    if (x > scrollLeft + clientWidth || x + width < scrollLeft) frame.current!.scrollLeft = x - 20;
  }, [box, isDrawing, scale]);

  function place(event: MouseEvent<HTMLElement>): [number, number] {
    const box = event.currentTarget.getBoundingClientRect();
    return [Math.max(0, (event.clientX - box.left) / scale), Math.max(0, (event.clientY - box.top) / scale)];
  }
  const under = (event: MouseEvent<HTMLElement>) => smallestAt(preview.elements, ...place(event));

  const outline = (box: Box) => {
    const [left, top, width, height] = box.map((n) => n * scale);
    return { left, top, width, height };
  };

  return (
    // min-w-0: or it would stay as wide as the picture when the phone is folded.
    <div className="relative min-h-0 min-w-0">
      <div
        ref={frame}
        role="group"
        aria-label="Picture of the page"
        tabIndex={0}
        className="h-full overflow-auto bg-white outline-offset-[-3px] outline-[#0B4550] focus-visible:outline-3"
      >
        <div
          ref={surface}
          className={isTool ? "relative cursor-pointer" : "relative cursor-crosshair"}
          style={{ width: preview.width * scale, height: preview.height * scale }}
          onClick={(event) => !isDrawing && onTap(under(event), ...place(event))}
          // With a finger, that's how the page is scrolled.
          onPointerDown={(event) => isDrawing && event.pointerType === "mouse" && dragging.start(event, (at, from) => (box && isClick(from, at) ? box : drawn(from, at, preview)))}
          onPointerUp={dragging.end}
          onPointerCancel={dragging.end}
          onPointerMove={(event) => {
            dragging.move(event);
            if (event.pointerType === "mouse" && !isTool && !isDrawing) setHovered(under(event));
          }}
          onPointerLeave={() => setHovered(null)}
          // So that tests know where to tap.
          data-elements={"megooTesting" in window ? JSON.stringify(preview.elements.map(({ text, label, box }) => ({ text, label, box }))) : undefined}
        >
          {/* eslint-disable-next-line @next/next/no-img-element -- it's private, and has its right size already */}
          <img src={`/api/pictures/${preview.picture_id}`} alt="The page" className="size-full select-none" draggable={false} />
          {likely.map((box, i) => (
            <div key={i} className="pointer-events-none absolute rounded-sm shadow-[0_0_0_1px_#ffffffb3] outline-1 outline-dashed outline-[#0B4550]" style={outline(box)} />
          ))}
          {hovered !== null && !isDrawing && preview.elements[hovered] && (
            <div className="pointer-events-none absolute rounded-sm shadow-[0_0_0_2px_#fff] outline-2 outline-dashed outline-[#0B4550]" style={outline(preview.elements[hovered].box)} />
          )}
          {watched.map((box, i) => (
            <div key={i} className="pointer-events-none absolute rounded-sm border-2 border-[#0B4550] shadow-[0_0_0_1px_#fff]" style={outline(box)} />
          ))}
          {tapping && (
            <div
              className="pointer-events-none absolute size-11 -translate-1/2 animate-pulse rounded-full border-4 border-[#0B4550] shadow-[0_0_0_2px_#fff,inset_0_0_0_2px_#fff]"
              style={{ left: tapping.x * scale, top: tapping.y * scale }}
            />
          )}
          {picked && (
            <div
              className="pointer-events-none absolute rounded-sm bg-[#FFB71B]/30 shadow-[0_0_0_5px_#fff] outline-3 outline-[#0B4550]"
              style={outline(picked)}
            />
          )}
          {isDrawing && box && <DrawnBox box={box} page={preview} scale={scale} dragging={dragging} onBox={onBox} />}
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
