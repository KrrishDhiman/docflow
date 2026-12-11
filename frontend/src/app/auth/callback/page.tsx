"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { setStoredTokens } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";

export default function OAuthCallbackPage() {
  const router = useRouter();
  const { refreshMe } = useAuth();

  useEffect(() => {
    const hash = window.location.hash.replace(/^#/, "");
    const params = new URLSearchParams(hash);
    const access = params.get("access_token");
    const refresh = params.get("refresh_token");
    if (access && refresh) {
      setStoredTokens(access, refresh);
      void refreshMe().then(() => router.replace("/documents"));
    } else {
      router.replace("/login");
    }
  }, [refreshMe, router]);

  return (
    <div className="min-h-screen flex items-center justify-center bg-slate-50 text-sm text-slate-500">
      Completing Google sign-in...
    </div>
  );
}
