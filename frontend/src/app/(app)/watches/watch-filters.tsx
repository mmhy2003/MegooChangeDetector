"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useId, useRef, useState } from "react";

import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { SELECT } from "@/components/ui/select";

/** The filters are in the address, so that going back finds them again. */
export function WatchFilters({ tags }: { tags: string[] }) {
  const router = useRouter();
  const params = useSearchParams();
  const id = useId();
  const [search, setSearch] = useState(params.get("search") ?? "");
  const typing = useRef<ReturnType<typeof setTimeout>>(undefined);
  useEffect(() => () => clearTimeout(typing.current), []);

  function apply(name: string, value: string) {
    const next = new URLSearchParams(window.location.search);
    if (value.trim()) next.set(name, value.trim());
    else next.delete(name);
    router.replace(`/watches${next.size ? `?${next}` : ""}`, { scroll: false });
  }

  return (
    <search className="grid gap-2 @min-[36rem]:grid-cols-[1fr_12rem_12rem]">
      <div className="grid gap-1.5">
        <Label htmlFor={`${id}-search`}>Search</Label>
        <Input
          id={`${id}-search`}
          type="search"
          value={search}
          autoComplete="off"
          onChange={(event) => {
            const { value } = event.target;
            setSearch(value);
            clearTimeout(typing.current);
            typing.current = setTimeout(() => apply("search", value), 250);
          }}
        />
      </div>
      <div className="grid grid-cols-2 gap-2 @min-[36rem]:contents">
        <div className="grid min-w-0 gap-1.5">
          <Label htmlFor={`${id}-tag`}>Tag</Label>
          <select id={`${id}-tag`} className={SELECT} value={params.get("tag") ?? ""} onChange={(event) => apply("tag", event.target.value)}>
            <option value="">All</option>
            {tags.map((tag) => (
              <option key={tag}>{tag}</option>
            ))}
          </select>
        </div>
        <div className="grid min-w-0 gap-1.5">
          <Label htmlFor={`${id}-state`}>State</Label>
          <select id={`${id}-state`} className={SELECT} value={params.get("state") ?? ""} onChange={(event) => apply("state", event.target.value)}>
            <option value="">All</option>
            <option value="active">Active</option>
            <option value="paused">Paused</option>
            <option value="problem">With a problem</option>
          </select>
        </div>
      </div>
    </search>
  );
}
