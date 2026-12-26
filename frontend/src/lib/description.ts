/** Splits a description (see describe.py) into what's before, what's new and what's after it. */
export function newPart(description: string): [string, string, string] {
  const arrow = description.match(/^(.* → )(.*?)( and \d+ more)?$/s);
  if (arrow) return [arrow[1], arrow[2], arrow[3] ?? ""];
  const appeared = description.match(/^(.*? appeared: “)(.*)(”.*)$/s);
  if (appeared) return [appeared[1], appeared[2], appeared[3]];
  return [description, "", ""];
}
