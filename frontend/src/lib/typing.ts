/** What to send so that the site's field goes from `before` to `now`. */
export function typed(before: string, now: string): { backspaces: number; text: string } {
  const [from, to] = [[...before], [...now]]; // whole characters: an emoji is one press of Backspace
  let same = 0;
  while (same < to.length && to[same] === from[same]) same++;
  return { backspaces: from.length - same, text: to.slice(same).join("") };
}

/** The address in three parts, so that the site itself can stand out. */
export function hostOf(url: string): [string, string, string] {
  const parts = /^(https?:\/\/)([^/?#]+)(.*)$/.exec(url);
  return parts ? [parts[1], parts[2], parts[3]] : ["", "", url];
}
