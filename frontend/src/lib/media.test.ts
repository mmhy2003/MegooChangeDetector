import { expect, test } from "vitest";

import { fileName, hasEnding, isAddress, rulesForMedia, suggest } from "@/lib/media";
import { sentence, wordsFor } from "@/lib/rules";

const SIGNED = "https://scontent-a.cdn.example/v/t51/9523_n.jpg?oh=1&oe=6B39C24F&_nc_sid=1";

// The same as in backend/tests/fetching/test_media.py.
test("what's an address", () => {
  for (const text of [SIGNED, " HTTP://a.example/x ", "//cdn.example/a.jpg", "/media/a.JPG?x=1"]) expect(isAddress(text), text).toBe(true);
  const others = ["/orders", "a.jpg", "see https://a.example/a.jpg", "ftp://a.example/a.jpg", "javascript:alert(1)", "https://a.example/a.jpg\nhttps://a.example/b.jpg", "https://", "https://[a", "https://a.example:x/", "https://name:secret@a.example/a.jpg", `https://a.example/${"x".repeat(4000)}`, "5", ""];
  for (const text of others) expect(isAddress(text), text).toBe(false);
});

test("the ending says what it is", () => {
  const types = { picture: "jpg jpeg png webp gif avif bmp", video: "mp4 m4v webm mov ogv", sound: "mp3 m4a aac ogg oga opus wav flac", text: "html svg m3u8 mpd pdf php" };
  for (const [type, endings] of Object.entries(types)) for (const ending of endings.split(" ")) expect(suggest(`https://a.example/x.${ending}?a=b.zip`, "x"), ending).toBe(type);
  expect(suggest("https://a.example/x.MP4#t=5", "avatar")).toBe("video");
});

test("without one, the value's name does", () => {
  const by = (name: string, url = "https://a.example/get?id=5") => suggest(url, name);
  for (const name of ["avatar_url", "profilePic", "Thumbnail", "image", "logo-large", "photoURL"]) expect(by(name), name).toBe("picture");
  expect([by("video_url"), by("audio")]).toEqual(["video", "sound"]);
  for (const name of ["picky", "videos_count", "url", "imageless", "0"]) expect(by(name), name).toBe("text");
  expect(by("avatar", "https://a.example/avatar.svg")).toBe("text");
  expect(by("video", "https://a.example/live.m3u8")).toBe("text");
  expect(suggest("Paris", "avatar")).toBe("text");
});

test("names of files", () => {
  expect(fileName(SIGNED)).toBe("9523_n.jpg");
  expect(fileName("https://a.example/my%20clip.mp4?x=1")).toBe("my clip.mp4");
  expect(fileName("https://a.example/100%.mp4")).toBe("100%.mp4");
  expect(fileName("https://a.example/download?id=5")).toBe("a.example/download");
  expect([hasEnding(SIGNED), hasEnding("https://a.example/download?id=5.mp4")]).toEqual([true, false]);
});

test("what to hear about", () => {
  const words = (type: "picture" | "video" | "sound") => rulesForMedia(type).map(({ rule }) => wordsFor(rule, null));
  expect(words("picture")).toEqual(["it's a different picture", "it disappears or comes back"]);
  expect(words("video")).toEqual(["it's another file", "it disappears or comes back"]);
  expect(words("sound")).toEqual(words("video"));
  expect(sentence({ rule: "other_file", wanted: null, point: null }, "value")).toBe("it's another file");
});
