import { useEffect, useId, useRef, useState, type KeyboardEvent, type PointerEvent, type RefObject } from "react";

import { CORNERS, moved, sized, type Corner, type Page, type Point } from "@/lib/box";
import type { Box } from "@/lib/types";

const HANDLE = 44; // pixels each way, so that a finger finds it
const EDGE = 40; // pixels. Closer to the edge of what can be seen, the page scrolls along
const STEP = 10;

type Drag = { box: (at: Point) => Box; client: Point; timer: ReturnType<typeof setInterval> };

/** What dragging does to a box. `frame` is what scrolls, `surface` is the whole page in it. */
export function useDragging(frame: RefObject<HTMLElement | null>, surface: RefObject<HTMLElement | null>, scale: number, onBox: (box: Box) => void) {
  const drag = useRef<Drag | null>(null);
  const latest = useRef({ scale, onBox });
  useEffect(() => void (latest.current = { scale, onBox }));

  function place([x, y]: Point): Point {
    const edge = surface.current!.getBoundingClientRect();
    return [(x - edge.left) / latest.current.scale, (y - edge.top) / latest.current.scale];
  }
  const show = () => drag.current && latest.current.onBox(drag.current.box(place(drag.current.client)));

  /** Close to the edge of what can be seen, the page goes on under the finger. */
  function scrollAlong() {
    if (!drag.current || !frame.current) return;
    const seen = frame.current.getBoundingClientRect();
    const [x, y] = drag.current.client;
    const speed = (at: number, start: number, end: number) => (at < start + EDGE ? -12 : at > end - EDGE ? 12 : 0);
    const [left, top] = [frame.current.scrollLeft, frame.current.scrollTop];
    frame.current.scrollBy(speed(x, seen.left, seen.right), speed(y, seen.top, seen.bottom));
    if (left !== frame.current.scrollLeft || top !== frame.current.scrollTop) show();
  }
  function end() {
    clearInterval(drag.current?.timer);
    drag.current = null;
  }
  useEffect(() => () => clearInterval(drag.current?.timer), []);

  return {
    /** `box` says what it is, from where the pointer is on the page. */
    start(event: PointerEvent<HTMLElement>, box: (at: Point, from: Point) => Box) {
      if (event.button !== 0) return;
      event.preventDefault(); // or it would select what's under it
      event.stopPropagation();
      event.currentTarget.setPointerCapture(event.pointerId);
      const client: Point = [event.clientX, event.clientY];
      const from = place(client);
      end();
      drag.current = { client, box: (at) => box(at, from), timer: setInterval(scrollAlong, 30) };
    },
    move(event: PointerEvent<HTMLElement>) {
      if (!drag.current) return;
      drag.current.client = [event.clientX, event.clientY];
      show();
    },
    end,
  };
}

type Props = {
  box: Box;
  page: Page;
  scale: number;
  dragging: ReturnType<typeof useDragging>;
  onBox: (box: Box) => void;
};

/** A box on the page, to be moved and sized: with the mouse, a finger or the arrow keys. */
export function DrawnBox({ box, page, scale, dragging, onBox }: Props) {
  const [x, y, width, height] = box;
  const [left, top, wide, tall] = box.map((n) => n * scale);
  const hintId = useId();
  const words = `Box, ${width} by ${height}, ${x} from the left, ${y} from the top`;
  // Said once it holds still, and not at every step.
  const [said, setSaid] = useState("");
  useEffect(() => {
    const timer = setTimeout(() => setSaid(words), 600);
    return () => clearTimeout(timer);
  }, [words]);
  const events = { onPointerMove: dragging.move, onPointerUp: dragging.end, onPointerCancel: dragging.end };

  function press(event: KeyboardEvent) {
    const by = event.altKey ? 1 : STEP;
    const [dx, dy] = { ArrowLeft: [-by, 0], ArrowRight: [by, 0], ArrowUp: [0, -by], ArrowDown: [0, by] }[event.key] ?? [0, 0];
    if (!dx && !dy) return;
    event.preventDefault();
    onBox(event.shiftKey ? sized(box, "se", Math.max(dx, 16 - width), Math.max(dy, 16 - height), page) : moved(box, dx, dy, page));
  }

  /** Just outside of the corner, so that those of a small box don't lie on each other. But never off the page. */
  function middleOf(corner: Corner): Point {
    const outside = HANDLE / 2 - 6;
    const inside = (at: number, end: number) => Math.min(Math.max(at, HANDLE / 2), Math.max(HANDLE / 2, end - HANDLE / 2));
    return [
      inside(corner.endsWith("w") ? left - outside : left + wide + outside, page.width * scale),
      inside(corner.startsWith("n") ? top - outside : top + tall + outside, page.height * scale),
    ];
  }

  return (
    <>
      <p id={hintId} hidden>
        Move it with the arrow keys. With Shift, they change its size.
      </p>
      <p role="status" className="sr-only">
        {said}
      </p>
      <div
        role="group"
        aria-label={words}
        aria-describedby={hintId}
        tabIndex={0}
        data-box={box.join()}
        className="absolute cursor-move touch-none rounded-sm bg-[#FFB71B]/30 shadow-[0_0_0_5px_#fff] outline-3 outline-[#0B4550] focus-visible:outline-5"
        style={{ left, top, width: wide, height: tall }}
        onKeyDown={press}
        onClick={(event) => event.stopPropagation()}
        onPointerDown={(event) => {
          event.currentTarget.focus({ preventScroll: true });
          dragging.start(event, (at, from) => moved(box, at[0] - from[0], at[1] - from[1], page));
        }}
        {...events}
      />
      {CORNERS.map((corner) => {
        const [handleX, handleY] = middleOf(corner);
        return (
          <div
            key={corner}
            aria-hidden="true"
            data-corner={corner}
            className={`absolute grid touch-none place-items-center ${corner === "nw" || corner === "se" ? "cursor-nwse-resize" : "cursor-nesw-resize"}`}
            style={{ left: handleX - HANDLE / 2, top: handleY - HANDLE / 2, width: HANDLE, height: HANDLE }}
            onClick={(event) => event.stopPropagation()}
            onPointerDown={(event) => dragging.start(event, (at, from) => sized(box, corner, at[0] - from[0], at[1] - from[1], page))}
            {...events}
          >
            <span className="size-5 rounded-full border-3 border-[#0B4550] bg-white shadow-[0_0_0_2px_#fff]" />
          </div>
        );
      })}
    </>
  );
}
