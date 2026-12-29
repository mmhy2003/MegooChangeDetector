/** What the API gives. See the schemas in backend/app. */

export type Problem = { code: string; title: string; advice: string; since: string | null; failures: number };

export type RuleCode = "changes" | "contains" | "lacks" | "below" | "above" | "gone" | "added" | "word" | "picture" | "appears" | "replaced" | "looks" | "becomes" | "other_file";

/** The sign that a page writes before decimals. */
export type Point = "." | ",";

/** How different a part has to look. */
export type Level = "little" | "clearly" | "very";

/** When to tell about a part. `wanted` is the word, the number as "45.5", or a Level. */
export type Rule = { rule: RuleCode; wanted: string | null; point: Point | null };

/** What the user did to get a page ready. It's done again before every check. Kept as the API gave it. */
export type Step = {
  do: "tap" | "scroll" | "hide";
  words?: string;
  label?: string;
  needed?: boolean; // or else it's fine if it isn't there
  careful?: boolean; // the user was asked about it
} & Record<string, unknown>;

export type Area = Rule & {
  id: string;
  name: string;
  selector: string | null;
  exact: boolean; // picked, so it has to match one element
  box: Box | null; // drawn on the page. Then there's no selector
  may_disappear: boolean;
  path: PathPart[] | null; // the way to a value in the answer of an API. Then there's no selector either
  new_by: string | null; // for a list there: the name that tells whether an entry is new. "": anything in it
  show_as: ShowAs; // other than "text" only for an API
  address: string | null; // of a picture, a video or a sound, from the last check. null: there's none
  picture_id: string | null; // what it's compared with, if it's about how it looks
  text: string | null;
  now: string | null; // its state in words, such as "Not there"
};

// From an API

/** What a value is. All but a text are at an address. */
export type ShowAs = "text" | "picture" | "video" | "sound";

export type Method = "GET" | "POST";

/** One step on the way to a value. As in backend/app/fetching/values.py. */
export type PathPart = { name: string } | { at: number } | { by: string; is: string };

/** Where something is in an answer: names in groups, and places in lists. */
export type Place = (string | number)[];

/** Numbers with all their digits, a text with a number in it, lists and groups. */
export type Answer = string | boolean | null | { n: string } | { t: string; number: NonNullable<PageElement["number"]> } | { l: Answer[]; ids: string[] } | { g: [string, Answer][] };

export type Fetched = {
  id: string;
  state: "working" | "ready" | "failed";
  problem: Problem | null;
  excerpt: string; // the start of what the API said, if it failed
  is_page: boolean; // and that was a web page
  answer: Answer;
};

export type Loading = "automatic" | "quick" | "browser";

export type Watch = {
  id: string;
  kind: "page" | "api";
  request: { method: Method; body: string; headers: string[]; params: string[] } | null; // of an API. Its values are secret
  can_be_opened: boolean; // in the user's own browser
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
  login: LoginName | null;
  by_flaresolverr: boolean; // the site only shows the page to its browser
  areas: Area[];
  steps: Step[];
  steps_used: Record<string, string>; // when each was last needed, by its place in the list
  last_checked_at: string | null;
  next_check_at: string | null;
  checking: boolean;
  push: boolean | null; // null: as in Settings
  telegram: boolean | null;
  picture_id: string | null;
  wish: string; // what the user cares about, in their own words
  ai_off: boolean;
  ai_model_id: string | null; // null: the default one
  problem: Problem | null;
  missing_areas: string[];
  shortened: boolean; // only the start of a text is compared
  last_change: { id: string; found_at: string; read: boolean; before: string | null; after: string; picture_id: string | null } | null; // the picture is only there for an API
};

/** x, y, width, height */
export type Box = [number, number, number, number];

export type PageElement = {
  selector: string;
  tag: string;
  box: Box;
  parent: number | null;
  text: string;
  kind: "text" | "list" | "picture" | "empty" | "frame";
  label: string; // what a picture, a frame or an empty place says about itself
  front: boolean; // it lies in front of the page, like a popup
  number: { value: string; other: string | null; point: Point | null } | null; // if there's exactly one. `other`: how else it could be read
};

export type Preview = {
  id: string;
  url: string;
  state: "working" | "ready" | "failed";
  problem: Problem | null;
  needs_login: boolean; // it was opened without a login, and seems to need one
  is_data: boolean; // it's from an API, which can be watched without the browser
  title: string;
  picture_id: string | null;
  width: number;
  height: number;
  shortened: boolean; // the page is longer than the picture
  text_shortened: boolean; // its text is longer than what is compared
  elements: PageElement[];
  steps: Step[]; // after which this is what's there
  step_problem: string | null; // what couldn't be tapped
  covered: boolean; // something lies in front of a large part of it
  tappable: { words: string; x: number; y: number; front: boolean }[];
  moving: Box[]; // where something moves by itself. Known a few seconds later
  live: "opening" | "open" | null; // the page stays open while the user gets it ready
  busy: boolean; // with the last action
  number: number; // of that action
  note: string | null; // why nothing has happened, or why it was closed
  question: { about: "risky" | "other_page"; words: string; url: string } | null;
  suggestion: Suggestion | null; // what AI found on it, if it was asked
};

export type SuggestedArea = { selector: string; exact: boolean; name: string; text: string; may_disappear: boolean; rule: RuleCode };

export type Suggestion = { state: "working" | "ready" | "failed"; areas: SuggestedArea[]; message: string | null };

export type ChangeListed = {
  id: string;
  watch: { id: string; name: string };
  found_at: string;
  read: boolean;
  description: string;
  highlight: string | null; // the new words in AI's sentence
  verdict: "none" | "waiting" | "alert" | "ignored" | "failed";
  decided_by: "ai" | "rule" | null; // null: nobody, so it was told
  reason: string | null;
  delivery: "none" | "waiting" | "sent" | "failed"; // of its alerts
};

export type ChangeList = { changes: ChangeListed[]; older: string | null; unread: number; ignored: number };

/** One of the two needs the user. */
export type Attention = { login: LoginName | null; watch: { id: string; name: string } | null; problem: Problem };

export type Part = { kind: "same" | "removed" | "added" | "skipped"; text: string };

export type ChangePicture = { id: string; width: number; height: number; boxes: Record<string, Box> };

/** What has happened to one part. Either its text, or how it looks. */
export type ChangedPart = {
  area_id: string | null;
  name: string;
  only_new: boolean;
  parts: Part[];
  is_picture: boolean;
  before_picture: ChangePicture | null; // null: it isn't kept any more
  after_picture: ChangePicture | null;
  places: Box[]; // where these two differ
};

export type Change = ChangeListed & {
  wish: string;
  feedback: "not_useful" | "should_have_told" | null;
  can_correct: boolean;
  kind: "page" | "api"; // of the watch
  url: string | null; // null: it can't be opened in the user's own browser
  texts: ChangedPart[];
  before_picture: ChangePicture | null;
  after_picture: ChangePicture | null;
};

export type Account = {
  timezone: string;
  time_format: "24h" | "12h";
  keep_pictures_days: number;
  app_address: string | null;
};

/** How times are written. */
export type Clock = Pick<Account, "timezone" | "time_format">;

/** ready: set up. on: in Settings, but each watch can differ. used: on in one of the two. */
export type AlertChannel = { ready: boolean; on: boolean; used: boolean; problem: string | null };

export type AlertChannels = { push: AlertChannel; telegram: AlertChannel };

export type AlertDevice = { id: string; name: string; created_at: string; last_sent_at: string | null; this_one: boolean };

export type TelegramState = {
  state: "off" | "waiting" | "asking" | "linked";
  bot: string | null;
  link: string | null; // while waiting
  who: string | null; // while asking
};

export type LoginName = { id: string; name: string; state: "new" | "ready" | "signed_out" };

export type Login = LoginName & {
  sign_in_url: string;
  signed_out_since: string | null;
  automatic: "off" | "trying" | "on"; // Sign in for me
  automatic_message: string | null; // why it didn't work the last time
  username: string | null;
  watches: { id: string; name: string }[];
};

/** Of FlareSolverr, which tries to pass Cloudflare's check. */
export type CloudflareState = { state: "off" | "ready" | "not_answering" };

export type AiProvider = "openai" | "anthropic" | "gemini" | "mistral" | "openrouter" | "ollama" | "other";

export type AiModel = {
  id: string;
  name: string;
  provider: AiProvider;
  model: string;
  address: string | null;
  has_key: boolean;
  is_default: boolean;
  state: "trying" | "ready" | "failed";
  note: string | null; // what its trial showed
  problem: string | null;
  // this month
  requests: number;
  tokens_in: number;
  tokens_out: number;
};

/** Whether what it's asked stays with the user. Ollama also passes on to models of its own cloud. */
export const isLocal = ({ provider, model }: AiModel) => provider === "ollama" && !/[-:]cloud$/.test(model);
