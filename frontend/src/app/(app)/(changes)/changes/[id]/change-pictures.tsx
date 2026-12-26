"use client";

import { useState } from "react";

import type { ChangePicture } from "@/lib/types";

const SIDES = { before: "Before", after: "After" };

type Props = { before: ChangePicture | null; after: ChangePicture | null; areas: string[] };

export function ChangePictures({ before, after, areas }: Props) {
  const [side, setSide] = useState<keyof typeof SIDES>(after ? "after" : "before");
  const picture = side === "after" ? after : before;
  if (!before && !after) return <p className="text-sm text-muted-foreground">There are no pictures of this change.</p>;
  return (
    <section className="grid gap-2">
      <fieldset className="grid grid-cols-2 gap-1 rounded-lg border bg-background p-1">
        <legend className="sr-only">Picture</legend>
        {(["before", "after"] as const).map((value) => (
          <label
            key={value}
            className="relative flex min-h-11 cursor-pointer items-center justify-center rounded-md text-sm text-muted-foreground has-checked:bg-card has-checked:font-semibold has-checked:text-foreground has-checked:shadow-sm has-focus-visible:outline-2 dark:has-checked:bg-secondary"
          >
            <input
              type="radio"
              name="side"
              value={value}
              checked={side === value}
              onChange={() => setSide(value)}
              className="absolute inset-0 cursor-pointer appearance-none rounded-md outline-none"
            />
            {SIDES[value]}
          </label>
        ))}
      </fieldset>
      {picture ? (
        <a
          href={`/api/pictures/${picture.id}`}
          target="_blank"
          rel="noopener"
          aria-label={`Open the picture from ${side} the change`}
          className="relative block overflow-hidden rounded-lg border bg-white outline-offset-2 focus-visible:outline-2"
        >
          {/* eslint-disable-next-line @next/next/no-img-element -- it's private, and has its right size already */}
          <img
            src={`/api/pictures/${picture.id}`}
            width={picture.width}
            height={picture.height}
            alt={`The page ${side} the change`}
            className="h-auto w-full"
          />
          <svg viewBox={`0 0 ${picture.width} ${picture.height}`} className="absolute inset-0 size-full" aria-hidden="true">
            {areas.map((id) => {
              const box = picture.boxes[id];
              if (!box) return null;
              const [x, y, width, height] = box;
              return (
                <rect key={id} data-area={id} x={x} y={y} width={width} height={height} rx="4" fill="#FFB71B" fillOpacity="0.3" stroke="#0B4550" strokeWidth="6" />
              );
            })}
          </svg>
        </a>
      ) : (
        <p className="py-6 text-center text-sm text-muted-foreground">There&apos;s no picture from {side} the change.</p>
      )}
    </section>
  );
}
