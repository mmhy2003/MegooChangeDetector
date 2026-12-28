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
  function followEntry(element, { tag, item: { tag: entryTag, text, place, others } }) {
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

  /** What a selector is about. With `exact`, a second match means that it's unclear. */
  function partOf({ selector, exact }) {
    const found = matches(selector);
    return exact && found.length !== 1 ? null : (found.find(isVisible) ?? found[0] ?? null);
  }

  const pageHeight = () => Math.max(document.documentElement.scrollHeight, innerHeight);

  /**
   * With `exact`, a second match means that the page has changed, and it's unclear which one was meant.
   * With `look`, it also says what else there is to see. With `track`, it says what could be found again elsewhere. `lost` is what that was the last time.
   */
  function read({ targets, longest, hidden }) {
    if (hidden.length) hide({ parts: hidden, keep: targets.map(({ selector }) => selector) });
    return targets.map(({ selector, exact, look, track, lost, box, shot }) => {
      if (shot) {
        // Only how it looks matters, and nothing can be seen of what has no size.
        const place = placeOf({ selector, exact, box });
        return { text: "", long: false, box: place, seen: true, pictures: [], lost: null, unsure: false };
      }
      const found = matches(selector);
      let element = partOf({ selector, exact });
      let unsure = exact && track && !element && (found.length > 1 || !lost);
      if (exact && track && !unsure && lost?.item) {
        const followed = followEntry(element, lost);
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
    const found = element.getRootNode().querySelectorAll(selector); // of the document, or of its web component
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
    const alike = [...element.parentNode.children].filter((e) => e.localName === element.localName);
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

  // What lies in front of the page: popups, bars and the like

  const above = (element) => element.parentElement ?? element.getRootNode().host ?? null;
  const HIGH = 100; // a z-index that only things in front have

  /** Whether it was put in front of the page. A page can be one big fixed box itself, and that doesn't count. */
  function isLifted(element, half) {
    if (element.matches("dialog:modal, :popover-open")) return true;
    const { position, zIndex } = getComputedStyle(element);
    if (position !== "fixed" && !(position === "absolute" && Number(zIndex) >= HIGH)) return false;
    return element.textContent.length <= half;
  }

  // A popup can well say more than a page that is mostly pictures.
  const halfOfThePage = () => Math.max(200, document.body.innerText.length / 2);

  function isInFront(element, half = halfOfThePage()) {
    for (let e = element; e && e !== document.body && e !== document.documentElement; e = above(e)) if (isLifted(e, half)) return true;
    return false;
  }

  /** Whether it stays where it is in the window while the page scrolls. */
  function isFixed(element) {
    for (let e = element; e; e = above(e)) if (getComputedStyle(e).position === "fixed" || e.matches("dialog:modal")) return true;
    return false;
  }

  /** What's at a place in the window, also inside of web components. `behind`: not what is fixed to the window. */
  function deepest(x, y, { behind = false } = {}) {
    let [root, found] = [document, null];
    for (;;) {
      const here = root.elementsFromPoint(x, y).filter((e) => !behind || !isFixed(e))[0] ?? null;
      if (!here || here === found) return found;
      found = here;
      if (!here.shadowRoot) return found;
      root = here.shadowRoot;
    }
  }

  /** How many of 40 places in the window something in front covers. */
  function cover() {
    const half = halfOfThePage();
    let count = 0;
    for (let i = 0; i < 40; i++) {
      const found = deepest(((i % 8) + 0.5) * (innerWidth / 8), (Math.floor(i / 8) + 0.5) * (innerHeight / 5));
      if (found && isInFront(found, half)) count++;
    }
    return count;
  }

  // Tapping

  const TAPPABLE =
    "a, button, summary, label, input[type=button], input[type=submit], input[type=reset], input[type=image], input[type=checkbox], input[type=radio], " +
    "[role=button], [role=link], [role=tab], [role=menuitem], [role=checkbox], [role=switch], [onclick]";
  const TYPED = "input:not([type=button], [type=submit], [type=reset], [type=image], [type=checkbox], [type=radio]), textarea, select, [contenteditable]:not([contenteditable=false])";

  function closest(element, selector) {
    for (let e = element; e; e = above(e)) if (e.matches(selector)) return e;
    return null;
  }

  const MOST_WORDS = 100; // characters
  const shorten = (text) => text.slice(0, MOST_WORDS).toWellFormed();
  /** Without case, accents and numbers: "Accept all (12)" is the same button tomorrow. */
  const plain = (text) => squash(text.normalize("NFKD").replace(/\p{M}/gu, "").replace(/\(?\p{N}+\)?/gu, " ").toLowerCase());
  const sameWords = (one, other) => (plain(one) || plain(other) ? plain(one) === plain(other) : one === other);

  /** How to get to an element: through the web components around it. */
  function pathTo(element) {
    const path = [{ selector: selectorFor(element), into: null }];
    for (let host = element.getRootNode().host; host; host = host.getRootNode().host) path.unshift({ selector: selectorFor(host), into: "shadow" });
    return path;
  }

  /** What a tap at this element is about, or why it can't be repeated. */
  function tapOn(found) {
    if (!found || found === document.body || found === document.documentElement) return { reason: "nothing" };
    const control = closest(found, "label")?.control;
    if (closest(found, TYPED) || control?.matches(TYPED)) return { reason: "typing" };
    const target = closest(found, TAPPABLE);
    const element = target ?? found;
    // A web component that lets nobody in. Something is in there, but nobody knows what.
    if (!target && element.localName.includes("-") && !element.shadowRoot && !element.childElementCount && !element.textContent.trim()) return { reason: "unreachable" };
    const box = element.getBoundingClientRect();
    const form = element.closest("form");
    return {
      path: pathTo(element),
      tag: element.localName,
      words: shorten(wordsOf(element)),
      label: shorten(labelIn(element)),
      // Its middle can be something else, as with the dark part around a popup.
      isLarge: !target || (box.width > 400 && box.height > 200),
      box: [box.x, box.y],
      front: isInFront(element),
      sends: Boolean(form && form.method === "post" && element.matches("button:not([type=button], [type=reset]), input[type=submit], input[type=image]")),
    };
  }

  /** Every element, also in web components. */
  function* everything(root = document) {
    for (const element of root.querySelectorAll("*")) {
      yield element;
      if (element.shadowRoot) yield* everything(element.shadowRoot);
    }
  }

  /** Follows a path to where it ends. Null if it isn't clear. */
  function follow(path) {
    let [root, found] = [document, null];
    for (const { selector, into } of path) {
      let all = [];
      try {
        all = root.querySelectorAll(selector);
      } catch {} // not a selector
      if (all.length !== 1) return null;
      found = all[0];
      if (into === "shadow") root = found.shadowRoot;
      if (!root) return null;
    }
    return found;
  }

  /** The element of a tap at its place, if it's still the same one. */
  function atItsPlace({ path, tag, words, label }) {
    const found = follow(path);
    return found && isTheOne(found, { tag, words, label }) ? found : null;
  }

  function isTheOne(element, { tag, words, label }) {
    if (element.localName !== tag || !isVisible(element)) return false;
    return words ? sameWords(shorten(wordsOf(element)), words) : label ? sameWords(shorten(labelIn(element)), label) : !wordsOf(element) && !labelIn(element);
  }

  /** All that could be it, wherever they are. Nobody can tell those without words from each other. */
  function lookAlikes(tap) {
    if (!tap.words && !tap.label) return [];
    return [...everything()].filter((element) => isTheOne(element, tap));
  }

  /** Whether nothing lies over it. What isn't in the window at the moment can't be judged. */
  function isReachable(element) {
    const { x, y, width, height } = element.getBoundingClientRect();
    const [left, top] = [x + width / 2, y + height / 2];
    if (left < 0 || top < 0 || left >= innerWidth || top >= innerHeight) return true;
    for (let e = deepest(left, top); e; e = above(e)) if (e === element) return true;
    return false;
  }

  /** What can be tapped, for those who can't use the picture. */
  function tappables({ most }) {
    const half = halfOfThePage();
    const result = [];
    for (const element of everything()) {
      if (result.length >= most) break;
      if (!element.matches(TAPPABLE) || !isVisible(element) || (element.parentElement && closest(element.parentElement, TAPPABLE))) continue;
      const { x, y, width, height } = element.getBoundingClientRect();
      const words = shorten(wordsOf(element) || labelIn(element));
      if (width < 4 || height < 4 || !words || !isReachable(element)) continue;
      result.push({ words, x: x + width / 2, y: y + height / 2, front: isInFront(element, half) });
    }
    return result;
  }

  // Scrolling

  /** What scrolls: the window, or the largest thing in it that does. */
  function scroller() {
    const page = document.scrollingElement;
    if (page.scrollHeight > innerHeight + 1 && getComputedStyle(page).overflowY !== "hidden") return page;
    let [best, size] = [page, 0];
    for (const element of document.querySelectorAll("*")) {
      if (element.scrollHeight <= element.clientHeight + 1 || !/auto|scroll/.test(getComputedStyle(element).overflowY)) continue;
      const area = element.clientWidth * element.clientHeight;
      if (area > size) [best, size] = [element, area];
    }
    return best;
  }

  /** One height further down. How tall everything is, and whether that was the end. */
  function scrollOn() {
    const element = scroller();
    element.scrollBy({ top: element.clientHeight, behavior: "instant" });
    return [element.scrollHeight, element.scrollTop + element.clientHeight >= element.scrollHeight - 2];
  }

  const scrollBack = () => scroller().scrollTo({ top: 0, behavior: "instant" });

  // Hiding

  const HIDDEN = "data-megoo-hidden";

  function isThePart(element, { tag, id, classes }) {
    if (element.localName !== tag) return false;
    if (id && element.id === id) return true;
    if (!classes.length) return !id;
    return classes.filter((name) => element.classList.contains(name)).length >= classes.length / 2;
  }

  /** Hides parts wherever they are now, but never what's in `keep`, or something around that. Which ones were there. */
  function hide({ parts, keep }) {
    if (!document.adoptedStyleSheets.some((sheet) => sheet.isMegoos)) {
      const sheet = Object.assign(new CSSStyleSheet(), { isMegoos: true }); // a page's rules can forbid <style>, but not this
      sheet.replaceSync(`[${HIDDEN}], [${HIDDEN}] * { visibility: hidden !important }`);
      document.adoptedStyleSheets = [...document.adoptedStyleSheets, sheet];
    }
    const kept = keep.flatMap((selector) => (selector === null ? [] : matches(selector)));
    return parts.map((part) => {
      let found = matches(part.selector).filter((element) => isThePart(element, part));
      // At another place: only if it says itself what it is.
      if (!found.length && part.id) found = [document.getElementById(part.id)].filter((element) => element?.localName === part.tag);
      const names = part.classes.map((name) => `.${CSS.escape(name)}`).join("");
      if (!found.length && names) found = matches(part.tag + names);
      const [ours, theirs] = [found.filter((e) => !kept.some((other) => e.contains(other))), found.filter((e) => kept.some((other) => e.contains(other)))];
      for (const element of ours) element.setAttribute(HIDDEN, "");
      for (const element of theirs) element.removeAttribute(HIDDEN);
      return ours.length > 0;
    });
  }

  /** What to know a part by that is to be hidden. */
  function partAt({ selector }) {
    const [element] = matches(selector);
    if (!element) return null;
    const classes = [...element.classList].filter((name) => !STYLING.test(name)).slice(0, 20);
    return { selector, tag: element.localName, id: element.id, classes, words: shorten(wordsOf(element) || labelIn(element)) };
  }

  function list({ most, longest, mostEmpty }) {
    const half = halfOfThePage();
    const front = new WeakMap(); // whether an element is in front, from the one around it
    const elements = [];
    const nodes = [];
    const add = (element, rest) => {
      index.set(element, elements.length);
      nodes.push(element);
      elements.push({ selector: selectorFor(element), tag: element.localName, text: "", label: "", front: front.get(element), ...rest });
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
      front.set(element, front.get(element.parentElement) || isLifted(element, half));
      const isDrawing = element.localName === "svg" && !element.textContent.trim();
      for (let i = element.children.length - 1; i >= 0 && !isDrawing; i--) waiting.push(element.children[i]);
      if (isWrapper(element)) continue; // but look inside
      const box = boxOf(element);
      let parent = element.parentElement;
      while (parent && !index.has(parent)) parent = parent.parentElement;
      const around = parent ? index.get(parent) : null;
      // What's inside isn't ours to look at, or not to be chosen from out here.
      const isFrame = element.matches("iframe, frame") || (element.shadowRoot && !element.textContent.trim());
      if (isFrame) {
        if (box[2] >= SMALLEST_PICTURE && box[3] >= SMALLEST_PICTURE) add(element, { box, parent: around, kind: "frame", label: labelIn(element) });
        continue;
      }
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

  // Pictures of parts, see shots.py

  /** Where a part is on the whole page, or null if there's nothing to see. A box has to fit on the page. */
  function placeOf({ selector, exact, box }) {
    if (box) return box[1] + box[3] <= pageHeight() ? box : null;
    const element = partOf({ selector, exact });
    if (!element || !isVisible(element)) return null;
    const place = boxOf(element);
    return place[2] >= 1 && place[3] >= 1 ? place : null;
  }

  const PLACEHOLDER = 8; // pixels each way. Something smaller stands there until the real image has been loaded
  const isPlaceholder = ({ complete, naturalWidth, naturalHeight }) => complete && naturalWidth < PLACEHOLDER && naturalHeight < PLACEHOLDER;

  /** The picture that a part is about: the largest one in it. */
  function mainPicture(element) {
    let all = drawn(element);
    if (!all.length) all = [element, ...element.querySelectorAll("*")].slice(0, MOST_BACKGROUNDS).filter((e) => (e.matches(PICTURES) || backgroundOf(e)) && isVisible(e));
    const area = (e) => {
      const { width, height } = e.getBoundingClientRect();
      return width * height;
    };
    return all.reduce((best, e) => (best === null || area(e) > area(best) ? e : best), null);
  }

  /** The address of a picture that is a file, or null for one that is drawn on the page. */
  function fileOf(picture) {
    if (picture.localName === "video") return picture.poster || null;
    if (picture.localName !== "img") return backgroundOf(picture) ?? null;
    return (isPlaceholder(picture) && backgroundOf(picture)) || picture.currentSrc || picture.src;
  }

  function stateOf(image) {
    if (image.complete && !image.naturalWidth) return "failed";
    return !image.complete || isPlaceholder(image) ? "waiting" : "ready";
  }

  /**
   * Whether the images of a part are there. If one that fills half of it isn't, there's nothing to compare. Others
   * are `missing` if they could make a difference: from `least` of the surface on, all of them together.
   */
  function imagesOf({ selector, exact, box, shot, least }) {
    const element = box ? null : partOf({ selector, exact });
    if (shot === "image") {
      const picture = mainPicture(element);
      if (!picture) return { state: "no picture", missing: [] };
      const isItself = picture.localName === "img" && fileOf(picture) === (picture.currentSrc || picture.src);
      return { state: isItself ? stateOf(picture) : "ready", missing: [] };
    }
    const [left, top, width, height] = box ?? boxOf(element);
    // An image that isn't there yet can push a box down.
    const isPushed = box && [...document.images].some((image) => !image.complete && boxOf(image)[1] < top);
    const names = [];
    let [surface, isWaiting] = [0, false];
    for (const image of element?.localName === "img" ? [element] : (element ?? document).querySelectorAll("img")) {
      const state = stateOf(image);
      if (state === "ready" || (state === "waiting" && backgroundOf(image)) || !isVisible(image)) continue;
      const [x, y, wide, tall] = boxOf(image);
      const [shownWide, shownTall] = [Math.min(x + wide, left + width) - Math.max(x, left), Math.min(y + tall, top + height) - Math.max(y, top)];
      if (shownWide <= 0 || shownTall <= 0) continue;
      const share = (shownWide * shownTall) / (width * height);
      if (share >= 0.5) return { state, missing: [] };
      names.push(nameOf(image.currentSrc || image.src) ?? "");
      surface += share;
      isWaiting ||= state === "waiting";
    }
    const isMissed = surface >= least;
    const state = isPushed || (isMissed && isWaiting) ? "waiting for some" : names.length ? "waiting a little" : "ready";
    return { state, missing: isMissed ? names.sort() : [] };
  }

  const ALONE = "data-megoo-alone";
  const [LARGEST, SMALLEST] = [512, 32]; // pixels of the longer side, by itself
  const styled = ([width, height]) => `all: initial !important; display: block !important; width: ${width}px !important; height: ${height}px !important;`;

  /** How large an image is shown by itself. It keeps its proportions. */
  function sizeOf({ naturalWidth: width, naturalHeight: height }) {
    const longer = Math.max(width, height);
    const scale = Math.min(LARGEST, Math.max(SMALLEST, longer)) / longer;
    return [width, height].map((side) => Math.max(1, Math.round(side * scale)));
  }

  /** A canvas always shows the first picture of an animated one. */
  function canvasOf(image) {
    const canvas = document.createElement("canvas");
    const [width, height] = ([canvas.width, canvas.height] = sizeOf(image));
    canvas.style.cssText = styled([width, height]);
    const drawing = canvas.getContext("2d");
    drawing.imageSmoothingQuality = "high";
    drawing.drawImage(image, 0, 0, width, height);
    return canvas;
  }

  /**
   * Shows the picture of a part by itself: at the top left in front of everything, whatever its size on the page
   * and what lies on it. If it isn't a file, it stays in its place with everything else invisible, and this gives
   * back where that is.
   */
  function showAlone({ selector, exact, scripts }) {
    const picture = mainPicture(partOf({ selector, exact }));
    const file = fileOf(picture);
    if (!file) {
      picture.setAttribute(ALONE, "");
      const sheet = Object.assign(new CSSStyleSheet(), { isAlone: true });
      sheet.replaceSync(`* { visibility: hidden !important } [${ALONE}] { visibility: visible !important } [${ALONE}] * { visibility: inherit !important }
        html, body { background: #fff !important }`);
      document.adoptedStyleSheets = [...document.adoptedStyleSheets, sheet];
      return boxOf(picture);
    }
    const holder = document.createElement("div");
    holder.setAttribute(ALONE, "");
    holder.popover = "manual";
    holder.style.cssText = `${styled([LARGEST, LARGEST])} position: fixed !important; inset: 0 auto auto 0 !important; background: #fff !important; overflow: hidden !important;`;
    if (scripts && picture.localName === "img" && file === (picture.currentSrc || picture.src)) {
      holder.append(canvasOf(picture)); // the very one, because its address may work only once
    } else {
      const image = document.createElement("img");
      image.style.cssText = styled([LARGEST, LARGEST]);
      image.src = file;
      holder.append(image);
    }
    document.documentElement.append(holder);
    holder.showPopover();
    return "loading";
  }

  /** Its size, once it's there. */
  function aloneState({ scripts }) {
    const [canvas, image] = ["canvas", "img"].map((name) => document.querySelector(`[${ALONE}] > ${name}`));
    if (canvas) return [canvas.width, canvas.height];
    const state = stateOf(image);
    if (state !== "ready") return state;
    const size = sizeOf(image);
    if (scripts) image.replaceWith(canvasOf(image));
    else image.style.cssText = styled(size);
    return size;
  }

  /** Puts it on something dark. */
  function darken() {
    const holder = [...document.querySelectorAll(`[${ALONE}]`)].find((element) => element.popover === "manual");
    holder?.style.setProperty("background", "#222", "important");
    const sheet = document.adoptedStyleSheets.find((sheet) => sheet.isAlone);
    sheet?.insertRule("html, body { background: #222 !important }", sheet.cssRules.length);
  }

  function endAlone() {
    for (const element of document.querySelectorAll(`[${ALONE}]`)) {
      if (element.popover === "manual" && element.parentElement === document.documentElement) element.remove();
      else element.removeAttribute(ALONE);
    }
    document.adoptedStyleSheets = document.adoptedStyleSheets.filter((sheet) => !sheet.isAlone);
  }

  /** What to know something in front by, from one visit to the next. */
  function nameOfCover(element) {
    const { id, localName, classList } = element;
    const classes = [...classList].filter((name) => /^[a-z][a-z_-]{3,}$/i.test(name) && !STYLING.test(name)).sort();
    return [localName, id && !/\d{4}|:/.test(id) ? `#${id}` : "", ...classes.map((name) => `.${name}`)].join("").slice(0, 200);
  }

  /** What lies over a part there because it was put in front of the page, and isn't a label on it. */
  function whatIsInTheWay(found, element, area, half) {
    for (let e = found; e && e !== document.body && e !== document.documentElement; e = above(e)) {
      if (e === element) return null; // it's inside of the part
      if (!isLifted(e, half)) continue;
      let inside = element;
      while (inside && inside !== e) inside = above(inside);
      if (inside) continue; // the part is in it
      const around = e.offsetParent;
      if (getComputedStyle(e).position === "absolute" && around && around !== document.body && around.offsetWidth * around.offsetHeight <= area * 4) continue;
      return e;
    }
    return null;
  }

  /** What lies in front of a part, in a picture that is taken from the top of the page: names, and at how many of 25 places. */
  function coversOf({ selector, exact, box, tallest }) {
    const element = box ? null : partOf({ selector, exact });
    const [left, top, width, whole] = box ?? boxOf(element);
    const height = Math.min(whole, tallest);
    const half = halfOfThePage();
    const covers = new Map();
    for (let row = 0; row < 5; row++) {
      const y = top + (row + 0.5) * (height / 5);
      const isFar = y >= innerHeight; // what is fixed to the window isn't there in the picture
      scrollTo({ left: 0, top: isFar ? y - innerHeight / 2 : 0, behavior: "instant" });
      for (let column = 0; column < 5; column++) {
        const found = deepest(left + (column + 0.5) * (width / 5) - scrollX, y - scrollY, { behind: isFar });
        const cover = found && whatIsInTheWay(found, element, width * height, half);
        if (!cover) continue;
        const name = nameOfCover(cover);
        covers.set(name, (covers.get(name) ?? 0) + 1);
      }
    }
    scrollTo({ left: 0, top: 0, behavior: "instant" });
    return [...covers].filter(([, places]) => places >= 3).sort();
  }

  /** Everything that has to be known before a picture of a part is taken. Leaves the page at its top. */
  function examine(part) {
    scrollTo({ left: 0, top: 0, behavior: "instant" });
    const place = placeOf(part);
    return place && { place, ...imagesOf(part), covered: part.shot === "seen" ? coversOf(part) : [] };
  }

  const functions = { placeOf, examine, showAlone, aloneState, darken, endAlone, read, pickable: pickableThings, cover, deepest, tapOn, pathTo, atItsPlace, lookAlikes, follow, tappables, isReachable, scrollOn, scrollBack, hide, partAt };
  return { ...functions, itself: () => functions };
})()
