import { Logo } from "@/components/logo";

export function PageHeader({ title }: { title: string }) {
  return (
    <header className="flex items-center gap-2.5 px-4 pt-[calc(env(safe-area-inset-top)+1rem)] pb-3 sm:px-6 sm:pt-6">
      <Logo className="sm:hidden" />
      <h1 className="text-xl font-bold tracking-tight">{title}</h1>
    </header>
  );
}
