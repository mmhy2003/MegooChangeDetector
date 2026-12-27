"use client";

import { Keyboard, X } from "lucide-react";
import { useEffect, useRef, useState, type KeyboardEvent, type MouseEvent, type ReactNode, type TouchEvent } from "react";

import { useLoginBrowser, type Option, type Question } from "@/components/login-browser/use-login-browser";
import { FormError } from "@/components/form";
import { Button } from "@/components/ui/button";
import { hostOf, typed } from "@/lib/typing";
import { cn } from "@/lib/utils";

const WIDEST = 1280;
const TALLEST = 800;
const PIXELS = 2; // of the picture for each of the page, see SCALE in backend/app/logins/browser.py
const KEYS = ["Enter", "Tab", "Delete", "Home", "End", "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight"];
const EMPTY = " "; // so that Backspace has something to delete

type Props = {
  login: { id: string; name: string };
  level?: 1 | 2;
  onSaved: () => void;
  onClose: () => void;
};

/** A browser that runs on the server, for signing in to a site. It fills what it's put into. */
export function LoginBrowser({ login, level = 1, onSaved, onClose }: Props) {
  const root = useRef<HTMLDivElement>(null);
  const frame = useRef<HTMLDivElement>(null);
  const picture = useRef<HTMLButtonElement>(null);
  const field = useRef<HTMLInputElement>(null);
  const before = useRef(EMPTY);
  // Into a password field, or the phone's keyboard learns the password and suggests it later. In the
  // state, because React resets what is set on the element itself.
  const [secret, setSecret] = useState(false);

  const browser = useLoginBrowser(login.id, {
    onFocus(editable, secret, tapped) {
      setSecret(secret);
      if (!editable && tapped && document.activeElement === field.current) picture.current?.focus({ preventScroll: true });
    },
  });
  const { phase, send, resize } = browser;
  const isOpen = phase.name === "open";
  const Heading = level === 1 ? "h1" : "h2";

  // The phone's keyboard covers the page without making it smaller, so follow the part that can be seen.
  useEffect(() => {
    const view = window.visualViewport;
    const fit = () => {
      if (root.current && view) root.current.style.height = `${view.height}px`;
    };
    fit();
    view?.addEventListener("resize", fit);
    return () => view?.removeEventListener("resize", fit);
  }, []);

  useEffect(() => {
    let waiting: ReturnType<typeof setTimeout> | undefined;
    const observer = new ResizeObserver(([{ contentRect }]) => {
      clearTimeout(waiting);
      waiting = setTimeout(() => {
        const [w, h] = [Math.min(contentRect.width, WIDEST), Math.min(contentRect.height, TALLEST)].map(Math.round);
        if (h > 0) resize(w, h);
      }, 150);
    });
    observer.observe(frame.current!);
    return () => {
      clearTimeout(waiting);
      observer.disconnect();
    };
  }, [resize]);

  function startTyping() {
    if (!field.current) return;
    field.current.value = before.current = EMPTY;
    field.current.focus({ preventScroll: true });
  }

  function place({ clientX, clientY }: { clientX: number; clientY: number }) {
    const box = picture.current!.getBoundingClientRect();
    // Measured in the picture that's shown. For a moment after a change of size, it's stretched.
    const image = picture.current!.querySelector("img");
    const across = image?.naturalWidth ? image.naturalWidth / PIXELS / box.width : 1;
    const down = image?.naturalHeight ? image.naturalHeight / PIXELS / box.height : 1;
    return { x: Math.round((clientX - box.left) * across), y: Math.round((clientY - box.top) * down) };
  }

  function onClick(event: MouseEvent) {
    // Has to happen during the tap, or phones don't open their keyboard.
    startTyping();
    if (event.detail > 0) send({ t: "tap", ...place(event) }); // 0: it was the Enter key
  }

  const scroll = useScrolling(picture, (at, dx, dy) => send({ t: "scroll", ...at, dx, dy }), place);

  // Phone keyboards rewrite whole words, so compare the field with what it held instead of trusting keys.
  function onInput() {
    const now = field.current!.value;
    const { backspaces, text } = typed(before.current, now);
    for (let i = 0; i < backspaces; i++) send({ t: "key", k: "Backspace" });
    if (text) send({ t: "text", s: text });
    before.current = now;
    if (!now) field.current!.value = before.current = EMPTY;
  }

  function onKeyDown(event: KeyboardEvent) {
    if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      picture.current?.focus();
    } else if (KEYS.includes(event.key) && !event.ctrlKey && !event.metaKey && !event.altKey) {
      event.preventDefault();
      send({ t: "key", k: event.key === "Tab" && event.shiftKey ? "Shift+Tab" : event.key });
      if (event.key === "Enter" || event.key === "Tab") {
        field.current!.value = before.current = EMPTY;
        // It may lead to the password. Until the site has said what's next, better safe than sorry.
        setSecret(true);
      }
    }
  }

  const [scheme, host, rest] = hostOf(browser.url);
  return (
    <div ref={root} className="flex h-dvh flex-col bg-background">
      <header className="flex items-center gap-2 border-b bg-card py-1.5 pt-[calc(env(safe-area-inset-top)+0.375rem)] pr-1.5 pl-4">
        <div className="min-w-0 flex-1">
          <Heading className="truncate text-sm font-semibold">Sign in to {login.name}</Heading>
          <p data-testid="address" className="truncate text-sm text-muted-foreground">
            {scheme === "http://" && scheme}
            <span className="font-semibold text-foreground">{host}</span>
            {rest}
          </p>
        </div>
        <Button
          variant="ghost"
          size="icon"
          aria-label="Close"
          onClick={async () => {
            await browser.close();
            onClose();
          }}
        >
          <X className="size-5" aria-hidden="true" />
        </Button>
      </header>

      <div className="grid gap-2 px-3 pt-2 empty:hidden">
        <Hint />
        <FormError>{browser.notice}</FormError>
      </div>

      <div ref={frame} className="relative flex min-h-0 flex-1 justify-center overflow-hidden pt-2 has-[input:focus]:[&_button]:ring-3">
        <button
          ref={picture}
          type="button"
          aria-label="The site. Press Enter to type into it, and Escape to stop."
          disabled={!isOpen}
          onClick={onClick}
          {...scroll}
          className={cn(
            "h-full max-h-[800px] w-full max-w-[1280px] cursor-default touch-none bg-white ring-inset ring-ring outline-offset-[-3px] select-none focus-visible:outline-3 focus-visible:outline-ring",
            phase.name !== "open" && phase.name !== "saving" && "invisible",
          )}
        >
          {browser.picture && (
            // eslint-disable-next-line @next/next/no-img-element -- a live picture, not a file
            <img src={browser.picture} alt="" draggable={false} onLoad={() => browser.seen(browser.picture!)} className="block h-full w-full" />
          )}
        </button>
        {/* Off screen but not hidden, or it couldn't open the keyboard. 16 px keep iPhones from zooming in. */}
        <input
          ref={field}
          type={secret ? "password" : "text"}
          aria-label="Type into the site"
          tabIndex={-1}
          onInput={onInput}
          onKeyDown={onKeyDown}
          autoComplete="off"
          autoCapitalize="none"
          autoCorrect="off"
          spellCheck={false}
          className="pointer-events-none absolute top-0 left-0 size-px text-base opacity-0"
        />
        {phase.name === "opening" && (
          <Over>
            Opening the site…
            {browser.slow && <span className="text-sm">This takes longer than usual. If it stays like this, look at “make logs” on the server.</span>}
          </Over>
        )}
        {phase.name === "ended" && (
          <Over>
            {phase.message}
            <Button onClick={() => browser.startAgain()}>Start again</Button>
          </Over>
        )}
        {phase.name === "another" && (
          <Over>
            {phase.message}
            <Button onClick={() => browser.startAgain(true)}>Close it and go on</Button>
          </Over>
        )}
        {phase.name === "saved" && (
          <Over>
            {savedText(phase.watches)}
            <Button onClick={onSaved}>Done</Button>
          </Over>
        )}
        {browser.options && <Options options={browser.options} onChoose={browser.choose} />}
        {browser.question && <Ask question={browser.question} onAnswer={browser.answer} />}
      </div>

      <footer className="border-t bg-card px-3 pt-2 pb-[calc(env(safe-area-inset-bottom)+0.5rem)]">
        <p role="status" className="pb-2 text-sm empty:hidden">
          {phase.name === "saving" && "Making sure that the session works. This can take a minute…"}
          {phase.name === "open" && browser.passing && "Passing Cloudflare's check…"}
        </p>
        <div className="flex gap-2">
          <Button variant="outline" className="flex-1 pointer-fine:hidden" disabled={!isOpen} onClick={startTyping}>
            <Keyboard aria-hidden="true" />
            Keyboard
          </Button>
          <Button className="flex-1 sm:mx-auto sm:max-w-xs" disabled={!isOpen} onClick={browser.save}>
            Save session
          </Button>
        </div>
      </footer>
    </div>
  );
}

function savedText(watches: number): string {
  if (watches === 0) return "Signed in. Watches can use it now.";
  return watches === 1 ? "Signed in. 1 watch is being checked." : `Signed in. ${watches} watches are being checked.`;
}

function Over({ children }: { children: ReactNode }) {
  return (
    <div role="status" className="absolute inset-0 grid content-center justify-items-center gap-4 bg-background p-6 text-center">
      {children}
    </div>
  );
}

function Hint() {
  const [shown, setShown] = useState(true);
  if (!shown) return null;
  return (
    <div className="flex items-center gap-1 rounded-lg bg-accent py-1 pr-1 pl-3 text-sm">
      <p className="flex-1 py-1">Sign in, go to a page that only you can see, then save.</p>
      <Button variant="ghost" size="icon" aria-label="Put this away" onClick={() => setShown(false)}>
        <X aria-hidden="true" />
      </Button>
    </div>
  );
}

/** The site's own list is drawn outside of its page, so here's one of ours. */
function Options({ options, onChoose }: { options: Option[]; onChoose: (value?: string) => void }) {
  const first = useRef<HTMLButtonElement>(null);
  useEffect(() => first.current?.focus(), []);
  return (
    <div className="absolute inset-0 flex flex-col justify-end bg-black/30" onClick={() => onChoose()}>
      <ul aria-label="Choose one" className="max-h-full overflow-y-auto rounded-t-xl border-t bg-card shadow-xl" onClick={(event) => event.stopPropagation()}>
        {options.map(({ value, label, chosen, disabled }, i) => (
          <li key={i} className="border-b last:border-b-0">
            <button
              ref={i === 0 ? first : undefined}
              type="button"
              disabled={disabled}
              aria-pressed={chosen}
              onClick={() => onChoose(value)}
              className="min-h-11 w-full px-4 py-2 text-left outline-offset-[-3px] focus-visible:outline-3 disabled:text-muted-foreground aria-pressed:font-semibold"
              dir="auto"
            >
              {label || "–"}
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

function Ask({ question, onAnswer }: { question: Question; onAnswer: (ok: boolean) => void }) {
  return (
    <div className="absolute inset-0 grid content-center justify-items-center bg-black/30 p-4">
      <div role="alertdialog" aria-label="The site asks" className="grid w-full max-w-sm gap-4 rounded-xl border bg-card p-4 shadow-xl">
        <p className="max-h-60 overflow-y-auto wrap-anywhere whitespace-pre-line" dir="auto">
          {question.text}
        </p>
        <div className="flex gap-2">
          {question.can_cancel && (
            <Button variant="outline" className="flex-1" onClick={() => onAnswer(false)}>
              Cancel
            </Button>
          )}
          <Button autoFocus className="flex-1" onClick={() => onAnswer(true)}>
            OK
          </Button>
        </div>
      </div>
    </div>
  );
}

type Place = { x: number; y: number };

/** Sends scrolling at most once per picture that the screen draws. */
function useScrolling(
  target: React.RefObject<HTMLElement | null>,
  send: (at: Place, dx: number, dy: number) => void,
  place: (event: { clientX: number; clientY: number }) => Place,
) {
  const last = useRef<{ clientX: number; clientY: number }>(undefined);
  const waiting = useRef<{ at: Place; dx: number; dy: number }>(undefined);
  const latest = useRef({ send, place });
  useEffect(() => void (latest.current = { send, place }));

  function add(event: { clientX: number; clientY: number }, dx: number, dy: number) {
    const at = latest.current.place(event);
    if (waiting.current) {
      waiting.current = { at, dx: waiting.current.dx + dx, dy: waiting.current.dy + dy };
      return;
    }
    waiting.current = { at, dx, dy };
    requestAnimationFrame(() => {
      const { at, dx, dy } = waiting.current!;
      waiting.current = undefined;
      latest.current.send(at, Math.round(dx), Math.round(dy));
    });
  }

  useEffect(() => {
    // React's own listener for the wheel can't keep the page around it from scrolling.
    const element = target.current!;
    const onWheel = (event: WheelEvent) => {
      event.preventDefault();
      add(event, event.deltaX, event.deltaY);
    };
    element.addEventListener("wheel", onWheel, { passive: false });
    return () => element.removeEventListener("wheel", onWheel);
  }, [target]);

  return {
    onTouchStart: (event: TouchEvent) => void (last.current = event.touches[0]),
    onTouchMove(event: TouchEvent) {
      const touch = event.touches[0];
      if (last.current) add(touch, last.current.clientX - touch.clientX, last.current.clientY - touch.clientY);
      last.current = touch;
    },
  };
}
