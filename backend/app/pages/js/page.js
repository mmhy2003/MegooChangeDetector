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

  /** With `exact`, a second match means that the page has changed, and it's unclear which one was meant. */
  function read({ targets, longest }) {
    return targets.map(({ selector, exact }) => {
      const found = matches(selector);
      if (exact && found.length !== 1) return null;
      const element = found.find(isVisible) ?? found[0];
      if (!element) return null;
      const text = textOf(element);
      return { text: text.slice(0, longest * 2), long: text.length > longest * 2, box: boxOf(element) };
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

  /**
   * Everything that can be picked, outermost first. And empty places in which something could appear, each with
   * `at`: how many elements are in front of it.
   */
  function pickable({ most, longest, mostEmpty }) {
    const elements = [];
    const empty = [];
    const inEmpty = (element) => empty.some((place) => place.element.contains(element));
    const index = new Map();
    const deadline = performance.now() + 5000;
    // By hand, because a TreeWalker calls back, which doesn't work on a page with scripts switched off.
    const waiting = [...document.body.children].reverse();
    while (waiting.length && elements.length < most && performance.now() < deadline) {
      const element = waiting.pop();
      if (SKIP.has(element.tagName) || !isVisible(element)) continue;
      for (let i = element.children.length - 1; i >= 0; i--) waiting.push(element.children[i]);
      if (isWrapper(element)) continue; // but look inside
      const box = boxOf(element);
      let parent = element.parentElement;
      while (parent && !index.has(parent)) parent = parent.parentElement;
      const around = parent ? index.get(parent) : null;
      const whole = element.textContent.length > 5000 ? element.textContent.slice(0, 5000) : textOf(element);
      if (!whole.trim()) {
        const hint = empty.length < mostEmpty && !inEmpty(element) ? hintOf(element) : null;
        if (hint) empty.push({ element, selector: selectorFor(element), parent: around, hint, at: elements.length });
        continue;
      }
      if (box[2] < 4 || box[3] < 4) continue;
      index.set(element, elements.length);
      elements.push({ selector: selectorFor(element), box, parent: around, text: whole.slice(0, longest * 4), tag: element.localName });
    }
    return { elements, empty: empty.map(({ selector, parent, hint, at }) => ({ selector, parent, hint, at })) };
  }

  return { read, pickable };
})()
