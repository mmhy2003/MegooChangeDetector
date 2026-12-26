"use client";

import { useRouter } from "next/navigation";

import { LoginBrowser } from "@/components/login-browser/login-browser";

export function SignInScreen({ login, back }: { login: { id: string; name: string }; back: string }) {
  const router = useRouter();
  const leave = () => {
    router.replace(back);
    router.refresh();
  };
  return (
    <main>
      <LoginBrowser login={login} onSaved={leave} onClose={leave} />
    </main>
  );
}
