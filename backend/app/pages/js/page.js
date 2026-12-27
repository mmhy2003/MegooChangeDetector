// Runs inside the page being watched. Python calls these functions through evaluate().
(() => {
  const SKIP = new Set(["SCRIPT", "STYLE", "NOSCRIPT", "TEMPLATE", "HEAD", "BR", "HR"]);
  // Tags of which a page usually has one, so they're steady places to start from.
  const LANDMARKS = new Set(["MAIN", "ARTICLE", "HEADER", "FOOTER", "NAV", "ASIDE", "FORM", "TABLE", "H1", "UL", "OL", "DL"]);
  // New ones are added at the end or the start all the time. For these, only the place from the start counts.
  const ITEMS = new Set(["LI", "TR", "TD", "TH", "DT", "DD", "TBODY", "THEAD", "TFOOT"]);

  // What styling tools make: "font-bold", "css-1x2y3z", "Price_value__kXmPq". They say how something
  // looks and not what it is, and change without notice.
  const STYLING =
    /^(css|sc|jsx|tw|styles?)-|__[\w-]{4,}$|^-?(font|text|bg|border|rounded|shadow|ring|flex|grid|gap|items|justify|self|place|order|col|row|space|divide|leading|tracking|align|whitespace|break|overflow|object|opacity|transition|duration|ease|animate|cursor|select|size|min|max|inset|top|left|right|bottom|float|clear|line|list|decoration|underline|italic|uppercase|lowercase|capitalize|truncate|block|inline|hidden|visible|absolute|relative|fixed|sticky|static|container|sr|not)(-|$)/i;

  const isWrapper = (element) => getComputedStyle(element).display === "contents";

  function isVisible(element) {
    // Has no box of its own, but what's inside is there.
    if (isWrapper(element)) return [...element.childNodes].some((n) => (n.nodeType === 1 ? isVisible(n) : n.nodeType === 3 && n.data.trim()));
    return element.checkVisibility({ visibilityProperty: true, opacityProperty: true });
  }

  function matches(selector) {
    if (selector === null) return [document.body];
    try {
      if (!/^[/(]/.test(selector)) return [...document.querySelectorAll(selector)];
      const found = document.evaluate(selector, document, null, XPathResult.ORDERED_NODE_SNAPSHOT_TYPE, null);
      return Array.from({ length: found.snapshotLength }, (_, i) => found.snapshotItem(i)).filter((n) => n instanceof Element);
    } catch {
      return []; // not a selector
    }
  }

  function textOf(element) {
    // Browsers give the text of hidden elements too, but nobody can see it.
    if (!isVisible(element)) return "";
    if (isWrapper(element)) {
      return [...element.childNodes].map((n) => (n.nodeType === 1 ? textOf(n) : n.nodeType === 3 ? n.data : "")).join("\n");
    }
    if (element.matches("input:not([type=password]), textarea")) return element.value;
    return element.innerText ?? element.textContent;
  }

  /** Where it is on the whole page, not in the window. */
  function boxOf(element) {
    if (element === document.body) {
      // Its own height is often only that of the window.
      const { scrollWidth, scrollHeight } = document.documentElement;
      return [0, 0, Math.min(scrollWidth, innerWidth), scrollHeight];
    }
    const range = document.createRange();
    if (isWrapper(element)) range.selectNodeContents(element);
    const box = (isWrapper(element) ? range : element).getBoundingClientRect();
    return [box.x + scrollX, box.y + scrollY, box.width, box.height].map(Math.round);
  }

  const squash = (text) => text.replaceAll("\0", "").replace(/\s+/g, " ").trim();

  // Smaller ones are icons, or count visitors.
  const SMALLEST_PICTURE = 24; // pixels
  const MOST_BACKGROUNDS = 3000; // elements whose style is looked at

  /** What people see something in, even if it has no text. */
  const THINGS = "img, svg, canvas, video, iframe, frame, embed, object, input:not([type=hidden]), select, textarea, button, progress, meter";

  function isLarge(element, least) {
    // In the quick way, images aren't loaded and have no size.
    if (element.localName === "img" && !element.naturalWidth) return true;
    const { width, height } = element.getBoundingClientRect();
    return width >= least && height >= least;
  }

  const backgroundOf = (element) => getComputedStyle(element).backgroundImage.match(/url\("(.+?)"\)/)?.[1];

  function hash(text) {
    let h = 5381;
    for (let i = 0; i < text.length; i++) h = (Math.imul(h, 33) ^ text.charCodeAt(i)) >>> 0;
    return `${h.toString(36)}-${text.length}`;
  }

  /** What an image is known by. Many sites sign their addresses, so the rest of it changes with every visit. */
  function nameOf(address) {
    if (!address) return null;
    // Something very small stands there until the real one has been loaded.
    if (address.startsWith("data:")) return address.length < 150 ? null : `data:${hash(address)}`;
    try {
      const { protocol, pathname } = new URL(address, document.baseURI);
      return protocol === "blob:" ? "blob:" : pathname.slice(0, 500);
    } catch {
      return null;
    }
  }

  function picturesIn(element) {
    const names = new Set();
    const inside = [element, ...element.querySelectorAll("*")];
    inside.forEach((e, i) => {
      const address =
        e.localName === "img" ? e.currentSrc || e.src : e.localName === "video" ? e.poster : i < MOST_BACKGROUNDS ? backgroundOf(e) : null;
      const name = nameOf(address);
      if (name && !names.has(name) && isVisible(e) && isLarge(e, SMALLEST_PICTURE)) names.add(name);
    });
    return [...names].slice(0, 200);
  }

  function hasSomethingToSee(element) {
    if (!isVisible(element)) return false;
    if (!textOf(element).trim() && !element.querySelector("*") && !element.matches(THINGS) && !backgroundOf(element)) return false;
    const inside = [element, ...element.querySelectorAll("*")];
    // A text can be faded out by an element of its own.
    const says = (e) => !SKIP.has(e.tagName) && [...e.childNodes].some((n) => n.nodeType === 3 && n.data.trim()) && isVisible(e);
    if (inside.some(says)) return true;
    return inside.slice(0, MOST_BACKGROUNDS).some((e) => (e.matches(THINGS) || backgroundOf(e)) && isVisible(e) && isLarge(e, 4));
  }

  const LONGEST_REMEMBERED = 200; // characters

  /** What there is to know about an element, to tell later whether it's gone or only somewhere else. */
  function describe(element) {
    const around = [];
    for (let e = element.parentElement; e && e !== document.body && e !== document.documentElement && around.length < 5; e = e.parentElement) {
      around.push(selectorFor(e));
    }
    const [tag, text, pictures] = [element.localName, wordsOf(element), picturesIn(element)];
    return { tag, text, pictures, around, label: labelIn(element), item: entryOf(element) };
  }

  const wordsOf = (element) => squash(textOf(element)).slice(0, LONGEST_REMEMBERED).toWellFormed();

  // Entries of a list move up when one before them is gone, so their place says nothing about them.

  const ENTRIES = "li, tr, dt, dd";
  const MOST_ENTRIES = 500;

  /** What to know an entry by, and which other ones there are. */
  function entryOf(element) {
    const entry = element.closest(ENTRIES);
    if (!entry) return null;
    const others = [...entry.parentElement.children].filter((e) => e !== entry && e.localName === entry.localName);
    return {
      tag: entry.localName,
      text: wordsOf(entry),
      place: element === entry ? null : [...entry.getElementsByTagName(element.localName)].indexOf(element),
      others: others.slice(0, MOST_ENTRIES).map((e) => hash(wordsOf(e))),
    };
  }

  /** How many of the words are the same, from 0 to 1. From a half on, it can be the same entry. */
  function likeness(one, other) {
    const [a, b] = [one, other].map((text) => new Set(text.toLowerCase().split(" ")));
    return [...a].filter((word) => b.has(word)).length / Math.max(a.size, b.size);
  }

  /** The same entry as the last time, wherever it is now. Or "gone", or "unsure". `element` is what's at its place. */
  function follow(element, { tag, item: { tag: entryTag, text, place, others } }) {
    const here = element?.closest(entryTag);
    if (here && wordsOf(here) === text) return element;
    const all = here ? [...here.parentElement.children].filter((e) => e.localName === entryTag) : [...document.getElementsByTagName(entryTag)];
    const moved = all.find((e) => wordsOf(e) === text);
    if (moved) return (place === null ? moved : moved.getElementsByTagName(tag)[place]) ?? "unsure";
    if (here && others.length === 0) return element;
    const known = new Set(others);
    // Of those that weren't there, how much it's like the one at its place, and like the best of the others.
    const like = (e) => (known.has(hash(wordsOf(e))) ? 0 : likeness(wordsOf(e), text));
    const [atPlace, elsewhere] = [here ? like(here) : 0, Math.max(0, ...all.filter((e) => e !== here).map(like))];
    if (atPlace >= 0.5 && atPlace >= elsewhere) return element; // it says something a little different now
    if (elsewhere >= 0.5) return "unsure"; // moved, and not quite the same
    return here && !known.has(hash(wordsOf(here))) ? "unsure" : "gone";
  }

  /** Whether something that isn't found could still be on the page. */
  function couldBeSomewhere({ tag, text, pictures, around, label, item }) {
    const isIt = (e) => {
      if (!isVisible(e)) return false;
      if (text) return wordsOf(e) === text;
      if (pictures.length) return picturesIn(e)[0] === pictures[0];
      return label ? labelIn(e) === label : !wordsOf(e); // without any description, each one without words could be it
    };
    // Entries have been looked for already, and the same words can be in each of them.
    if (!item && [...document.getElementsByTagName(tag)].some(isIt)) return true;
    // If what was around it is gone as well, the page has been rebuilt.
    return around.filter((selector) => matches(selector).length === 1).length < around.length / 2;
  }

  /**
   * With `exact`, a second match means that the page has changed, and it's unclear which one was meant.
   * With `look`, it also says what else there is to see. With `track`, it says what could be found again elsewhere. `lost` is what that was the last time.
   */
  function read({ targets, longest }) {
    return targets.map(({ selector, exact, look, track, lost }) => {
      const found = matches(selector);
      let element = exact && found.length !== 1 ? null : (found.find(isVisible) ?? found[0]);
      let unsure = exact && track && !element && (found.length > 1 || !lost);
      if (exact && track && !unsure && lost?.item) {
        const followed = follow(element, lost);
        unsure = followed === "unsure";
        element = typeof followed === "string" ? null : followed;
      }
      if (!element) return { box: null, unsure: unsure || Boolean(exact && track && couldBeSomewhere(lost)) };
      const text = textOf(element);
      return {
        text: text.slice(0, longest * 2),
        long: text.length > longest * 2,
        box: boxOf(element),
        seen: !look || hasSomethingToSee(element),
        pictures: look ? picturesIn(element) : [],
        lost: track ? describe(element) : null,
      };
    });
  }

  const isOnly = (selector, element) => {
    const found = document.querySelectorAll(selector);
    return found.length === 1 && found[0] === element;
  };

  /** A selector that doesn't depend on where the element is, or null. */
  function anchor(element) {
    const { id } = element;
    // Sites make up ids such as "ember12345" and ":r1:" anew each time.
    if (id && !/\d{4}|:/.test(id) && isOnly(`#${CSS.escape(id)}`, element)) return `#${CSS.escape(id)}`;
    for (const name of ["data-testid", "data-id", "itemprop"]) {
      const value = element.getAttribute(name);
      if (value && value.length < 100 && isOnly(`[${name}=${JSON.stringify(value)}]`, element)) return `[${name}=${JSON.stringify(value)}]`;
    }
    const tag = CSS.escape(element.localName);
    for (const name of element.classList) {
      // Only names that a person wrote.
      if (/^[a-z][a-z_-]{3,}$/i.test(name) && !STYLING.test(name) && isOnly(`${tag}.${name}`, element)) return `${tag}.${name}`;
    }
    return LANDMARKS.has(element.tagName) && isOnly(tag, element) ? tag : null;
  }

  function step(element) {
    const tag = CSS.escape(element.localName);
    const alike = [...element.parentElement.children].filter((e) => e.localName === element.localName);
    const place = alike.indexOf(element) + 1;
    if (ITEMS.has(element.tagName)) return `${tag}:nth-of-type(${place})`;
    // Counted from both ends. If something is added before it, nothing matches, which is better
    // than taking its neighbour for it.
    return `${tag}:nth-of-type(${place}):nth-last-of-type(${alike.length - place + 1})`;
  }

  function selectorFor(element) {
    const steps = [];
    for (let e = element; e; e = e.parentElement) {
      const start = e === document.body ? "body" : anchor(e);
      if (start) return [start, ...steps].join(" > ");
      steps.unshift(step(e));
    }
    return steps.join(" > ");
  }

  // Empty by nature, or with something to see that isn't text.
  const NO_PLACE = "img, svg, picture, video, audio, canvas, iframe, object, embed, input, select, textarea, button, progress, meter";

  /** What an empty place says about itself, or null if nothing can be found there later. */
  function hintOf(element) {
    if (element.closest("svg") || element.matches(NO_PLACE) || element.querySelector(NO_PLACE)) return null;
    if (!anchor(element)) return null; // it couldn't be found again
    const classes = [...element.classList].filter((name) => /^[a-z][a-z_-]{3,}$/i.test(name) && !STYLING.test(name));
    const names = [element.id, element.dataset.testid, element.getAttribute("aria-label"), ...classes];
    return [...new Set(names.filter(Boolean))].join(" ").slice(0, 60) || element.localName;
  }

  const PICTURES = "img, svg, canvas, video";

  /** Several entries of the same kind. */
  function isList(element) {
    if (element.matches("ul, ol, table, tbody, dl")) return true;
    const inside = [...element.children].filter((e) => !SKIP.has(e.tagName));
    if (inside.length < 3 || element.localName === "tr" || getComputedStyle(inside[0]).display === "inline") return false;
    const kinds = new Map();
    for (const { localName, className } of inside) {
      const kind = `${localName}.${className}`;
      kinds.set(kind, (kinds.get(kind) ?? 0) + 1);
    }
    const most = Math.max(...kinds.values());
    return most >= 3 && most >= inside.length * 0.6;
  }

  /** The pictures to look at in an element without text, itself included. */
  function drawn(element) {
    const all = [element, ...element.querySelectorAll(PICTURES)];
    return all.filter((e) => (e.matches(PICTURES) || backgroundOf(e)) && isVisible(e) && isLarge(e, SMALLEST_PICTURE));
  }

  function labelOf(picture) {
    const said = [
      picture.getAttribute("alt"),
      picture.getAttribute("aria-label"),
      picture.getAttribute("title"),
      picture.querySelector("title")?.textContent,
      picture.closest("figure")?.querySelector("figcaption")?.textContent,
    ];
    return squash(said.find((text) => text?.trim()) ?? "").slice(0, LONGEST_REMEMBERED).toWellFormed();
  }

  /** What an element without text says about itself, or a picture in it. */
  const labelIn = (element) => labelOf(element) || (drawn(element).map(labelOf).find(Boolean) ?? "");

  /**
   * Everything that can be picked, outermost first. And empty places in which something could appear, each with
   * `at`: how many elements are in front of it. `measure` says where the same elements are later.
   */
  function pickableThings(options) {
    const { nodes, ...found } = list(options);
    return { found, measure: () => nodes.map((e) => (e.isConnected ? boxOf(e) : null)) };
  }

  function list({ most, longest, mostEmpty }) {
    const elements = [];
    const nodes = [];
    const add = (element, rest) => {
      index.set(element, elements.length);
      nodes.push(element);
      elements.push({ selector: selectorFor(element), tag: element.localName, text: "", label: "", ...rest });
    };
    const empty = [];
    const inEmpty = (element) => empty.some((place) => place.element.contains(element));
    const index = new Map();
    const deadline = performance.now() + 5000;
    // By hand, because a TreeWalker calls back, which doesn't work on a page with scripts switched off.
    const waiting = [...document.body.children].reverse();
    while (waiting.length && elements.length < most && performance.now() < deadline) {
      const element = waiting.pop();
      if (SKIP.has(element.tagName) || !isVisible(element)) continue;
      const isDrawing = element.localName === "svg" && !element.textContent.trim();
      for (let i = element.children.length - 1; i >= 0 && !isDrawing; i--) waiting.push(element.children[i]);
      if (isWrapper(element)) continue; // but look inside
      const box = boxOf(element);
      let parent = element.parentElement;
      while (parent && !index.has(parent)) parent = parent.parentElement;
      const around = parent ? index.get(parent) : null;
      const whole = element.textContent.length > 5000 ? element.textContent.slice(0, 5000) : textOf(element);
      if (!whole.trim()) {
        const pictures = drawn(element);
        if (pictures.length) {
          add(element, { box, parent: around, kind: pictures.length > 1 ? "list" : "picture", label: labelIn(element) });
          continue;
        }
        const hint = empty.length < mostEmpty && !inEmpty(element) ? hintOf(element) : null;
        if (!hint) continue;
        empty.push({ element, selector: selectorFor(element), parent: around, hint, at: elements.length });
        if (box[2] >= SMALLEST_PICTURE && box[3] >= SMALLEST_PICTURE) add(element, { box, parent: around, kind: "empty", label: hint });
        continue;
      }
      if (box[2] < 4 || box[3] < 4) continue;
      add(element, { box, parent: around, text: whole.slice(0, longest * 4), kind: isList(element) ? "list" : "text" });
    }
    return { nodes, elements, empty: empty.map(({ selector, parent, hint, at }) => ({ selector, parent, hint, at })) };
  }

  return { read, pickable: pickableThings };
})()
