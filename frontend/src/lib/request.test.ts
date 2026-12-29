import { expect, test } from "vitest";

import { isUnencrypted, sameSite, secretParams } from "@/lib/request";

test("finds what looks like a key in an address", () => {
  const found = (url: string) => secretParams(url).found.map(({ name, value }) => `${name}=${value}`);
  expect(secretParams("api.example.com/x?api_key=ab%2Bc&page=2#part")).toEqual({ url: "api.example.com/x?page=2#part", found: [{ name: "api_key", value: "ab+c" }] });
  expect(secretParams("https://a.example/?token=1").url).toBe("https://a.example/");
  for (const name of ["key", "apikey", "APIKEY", "apiKey", "access_token", "client-secret", "password", "X-Amz-Signature", "accessToken"]) expect(found(`a.example?${name}=1`)).toEqual([`${name}=1`]);
  for (const name of ["keyword", "monkey", "page", "tokens_left", "q"]) expect(found(`a.example?${name}=1`)).toEqual([]);
  expect(found("a.example?key=")).toEqual([]);
  expect(found("a.example/x")).toEqual([]);
  expect(found("a.example?key=%zz")).toEqual(["key=%zz"]);
});

test("which addresses belong together, as in backend/app/fetching/request.py", () => {
  expect(sameSite("https://a.example/x", "a.example/y")).toBe(true);
  expect(sameSite("http://a.example/", "https://a.example/")).toBe(true);
  expect(sameSite("https://a.example/", "http://a.example/")).toBe(false);
  expect(sameSite("https://a.example/", "https://a.example:8443/")).toBe(false);
  expect(sameSite("https://a.example/", "https://b.example/")).toBe(false);
  expect(sameSite("https://a.example/", "")).toBe(false);
});

test("which addresses others can read", () => {
  expect(["http://a.example", " HTTP://a.example", "https://a.example", "a.example"].map(isUnencrypted)).toEqual([true, true, false, false]);
});
