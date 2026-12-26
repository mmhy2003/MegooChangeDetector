/** What the API gives. See the schemas in backend/app. */

export type Problem = { code: string; title: string; advice: string; since: string | null; failures: number };

export type Area = { id: string; name: string; selector: string | null; may_disappear: boolean; text: string | null };

export type Loading = "automatic" | "quick" | "browser";

export type Watch = {
  id: string;
  name: string;
  url: string;
  tags: string[];
  paused: boolean;
  created_at: string;
  every_minutes: number;
  active_from: string | null;
  active_to: string | null;
  active_days: number[];
  loading: Loading;
  areas: Area[];
  last_checked_at: string | null;
  next_check_at: string | null;
  checking: boolean;
  picture_id: string | null;
  problem: Problem | null;
  last_change: { id: string; found_at: string; read: boolean; before: string } | null;
};

/** x, y, width, height */
export type Box = [number, number, number, number];

export type PageElement = { selector: string; box: Box; parent: number | null; text: string };

export type Preview = {
  id: string;
  url: string;
  state: "working" | "ready" | "failed";
  problem: Problem | null;
  title: string;
  picture_id: string | null;
  width: number;
  height: number;
  shortened: boolean;
  elements: PageElement[];
};

export type ChangeListed = {
  id: string;
  watch: { id: string; name: string };
  found_at: string;
  read: boolean;
  description: string;
};

export type ChangeList = { changes: ChangeListed[]; older: string | null; unread: number };
