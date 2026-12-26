import { Logo } from "@/components/logo";

export default function AccountLayout({ children }: LayoutProps<"/">) {
  return (
    <main className="mx-auto flex min-h-dvh max-w-sm flex-col justify-center gap-6 px-4 py-8 sm:px-6">
      <Logo className="size-14" />
      {children}
    </main>
  );
}
