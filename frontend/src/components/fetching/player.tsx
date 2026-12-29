"use client";

import { Play, RefreshCw } from "lucide-react";
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode, type SyntheticEvent } from "react";

import { FormError } from "@/components/form";
import { Button } from "@/components/ui/button";
import { useAction } from "@/components/use-action";
import { api, ApiError } from "@/lib/api";
import { cn } from "@/lib/utils";

/** `begin` says what the app knows the player by, however many parts of a file it asks for. */
const Playing = createContext<{ playing?: string; begin: (id: string) => string }>({ begin: () => "" });

/** Of the players inside, one plays at a time. For the app, all of them are one. */
export function Players({ children }: { children: ReactNode }) {
  const [playing, setPlaying] = useState<string>();
  const player = useRef<string>(undefined);
  const begin = useCallback((id: string) => {
    setPlaying(id);
    return (player.current ??= crypto.getRandomValues(new Uint32Array(3)).join("-"));
  }, []);
  return <Playing value={useMemo(() => ({ playing, begin }), [playing, begin])}>{children}</Playing>;
}

const NO_SUCH_KIND = 4; // MediaError.MEDIA_ERR_SRC_NOT_SUPPORTED

type Problem = { message: string; needsCheck: boolean; checked: string | null };
/** `checked`: when the watch was. After another check, a problem says nothing any more. */
type Props = { id: string; name: string; type: "video" | "sound"; watch: string; paused: boolean; checked: string | null };

/** A video or a sound of an API, played through the app. Nothing is loaded before the user wants it. */
export function Player({ id, name, type, watch, paused, checked }: Props) {
  const { playing, begin } = useContext(Playing);
  const [source, setSource] = useState<string>(); // once it's known that it works
  const [last, setProblem] = useState<Problem>();
  const problem = last?.checked === checked ? last : undefined;
  const [isTrying, setIsTrying] = useState(false);
  const [hasSize, setHasSize] = useState(false);
  const media = useRef<HTMLVideoElement & HTMLAudioElement>(null);
  const { busy, error, act } = useAction();
  const isPlaying = playing === id && source !== undefined;
  const expired = `This ${type} can't be played. Its address may have expired.`;

  useEffect(() => {
    const element = media.current;
    if (!isPlaying || !element) return;
    element.src = source;
    element.focus();
    return () => {
      // A browser goes on loading what has only left the page, and that keeps its place.
      element.pause();
      element.removeAttribute("src");
      element.load();
    };
  }, [isPlaying, source]);

  async function start() {
    const player = `player=${begin(id)}`;
    setSource(undefined);
    setHasSize(false);
    setProblem(undefined);
    setIsTrying(true);
    try {
      await api(`/api/media/${id}/try?${player}`, { method: "POST" });
      setSource(`/api/media/${id}?${player}`);
    } catch (problem) {
      const known = problem instanceof ApiError ? problem : undefined;
      setProblem({ message: known?.message ?? expired, needsCheck: known?.code === "not_playable", checked });
    } finally {
      setIsTrying(false);
    }
  }

  function onError(event: SyntheticEvent<HTMLMediaElement>) {
    const isUnknown = event.currentTarget.error?.code === NO_SUCH_KIND;
    setSource(undefined);
    setProblem({ message: isUnknown ? `Your browser can't play this kind of ${type}.` : expired, needsCheck: !isUnknown, checked });
  }

  const common = { ref: media, tabIndex: 0, controls: true, autoPlay: true, "aria-label": name, onError };
  const looks = "outline-offset-2 focus-visible:outline-2";
  return (
    <div className="grid max-w-xl grid-cols-[minmax(0,1fr)] gap-2">
      {!isPlaying ? (
        <button
          type="button"
          aria-label={`Play ${name}`}
          disabled={isTrying}
          onClick={start}
          className={cn("group grid w-full cursor-pointer place-items-center rounded-lg border bg-muted hover:bg-accent disabled:cursor-default", looks, type === "video" ? "aspect-video" : "h-16")}
        >
          <span className="grid size-11 place-items-center rounded-full bg-primary text-primary-foreground group-disabled:opacity-50">
            <Play className="size-5 fill-current" aria-hidden="true" />
          </span>
        </button>
      ) : type === "video" ? (
        <video {...common} playsInline onLoadedMetadata={() => setHasSize(true)} className={cn("max-h-[70vh] w-full rounded-lg bg-black", looks, !hasSize && "aspect-video")} />
      ) : (
        <audio {...common} className={cn("w-full rounded-lg", looks)} />
      )}
      <p role="status" className="text-sm text-muted-foreground empty:hidden">
        {isTrying && "Loading…"}
      </p>
      <FormError>{problem?.message ?? error}</FormError>
      {problem?.needsCheck && (
        <Button
          type="button"
          variant="outline"
          disabled={busy}
          className="justify-self-start"
          onClick={async () => {
            if (await act(() => api(`/api/watches/${watch}/${paused ? "resume" : "check"}`, { method: "POST" }))) setProblem(undefined);
          }}
        >
          {paused ? <Play aria-hidden="true" /> : <RefreshCw aria-hidden="true" />}
          {paused ? "Resume" : "Check now"}
        </Button>
      )}
    </div>
  );
}
