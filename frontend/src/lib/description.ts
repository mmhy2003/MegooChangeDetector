/** Splits a description into what's before, what's new and what's after it. AI says itself what's new. */
export function newPart(description: string, highlight: string | null = null): [string, string, string] {
  if (highlight) {
    const at = description.lastIndexOf(highlight); // "from 5 to 5.5": the new one comes last
    if (at >= 0) return [description.slice(0, at), highlight, description.slice(at + highlight.length)];
  }
  // Without AI, see describe.py.
  const arrow = description.match(/^(.* → )(.*?)( and \d+ more)?$/s);
  if (arrow) return [arrow[1], arrow[2], arrow[3] ?? ""];
  const appeared = description.match(/^(.*? appeared: “)(.*)(”.*)$/s);
  if (appeared) return [appeared[1], appeared[2], appeared[3]];
  return [description, "", ""];
}
