import { useEffect, useState } from "react";

type Loaded = { of: string; picture?: string; problem?: string };

/** A picture as it is at its address now. It says why if it doesn't load, which an <img> can't. */
export function PictureNow({ src, name }: { src: string; name: string }) {
  const [loaded, setLoaded] = useState<Loaded>();
  useEffect(() => {
    const leaving = new AbortController();
    let picture: string | undefined;
    const load = async () => {
      const response = await fetch(src, { signal: leaving.signal });
      if (response.ok) {
        picture = URL.createObjectURL(await response.blob());
        setLoaded({ of: src, picture });
        return;
      }
      const answer = await response.json().catch(() => undefined);
      setLoaded({ of: src, problem: answer?.detail?.message ?? "The picture doesn't load." });
    };
    load().catch(() => !leaving.signal.aborted && setLoaded({ of: src, problem: "The picture doesn't load." }));
    return () => {
      leaving.abort();
      if (picture) URL.revokeObjectURL(picture);
    };
  }, [src]);

  const { picture, problem } = loaded?.of === src ? loaded : {};
  return (
    <div role="status" className="text-sm text-muted-foreground">
      {picture ? <Picture src={picture} alt={`${name}, as it is now`} /> : (problem ?? "Loading the picture…")}
    </div>
  );
}

export function Picture({ src, alt, className = "max-h-40" }: { src: string; alt: string; className?: string }) {
  // eslint-disable-next-line @next/next/no-img-element -- it's private, and has its right size already
  return <img src={src} alt={alt} className={`h-auto min-h-11 w-auto max-w-full min-w-11 rounded-md border bg-white object-contain ${className}`} />;
}
