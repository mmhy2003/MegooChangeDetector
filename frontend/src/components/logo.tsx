import { cn } from "@/lib/utils";

/** docs/design/logo.svg. Decorative: the name is always written next to it or in the title. */
export function Logo({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 96 96" aria-hidden="true" className={cn("size-8 shrink-0", className)}>
      <rect width="96" height="96" rx="22" fill="#0B4550" />
      <g fill="none" strokeWidth="12" strokeLinecap="round" strokeLinejoin="round">
        <path stroke="#fff" d="M23 73V35L42 57" />
        <path stroke="#FFB71B" d="M54 47L73 25V63" />
      </g>
    </svg>
  );
}
