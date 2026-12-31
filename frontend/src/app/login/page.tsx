"use client";

import { ThemeToggle } from "@/components/ThemeToggle";
import React, { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Sparkles } from "lucide-react";
import { ApiError, apiFetch, getApiBaseUrl } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type { TokenResponse } from "@/lib/types";

const loginSchema = z.object({
  email: z.email("Enter a valid email"),
  password: z.string().min(1, "Password is required"),
});

type LoginForm = z.infer<typeof loginSchema>;

export default function LoginPage() {
  const router = useRouter();
  const { applyTokenResponse } = useAuth();
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [demoLoading, setDemoLoading] = useState(false);

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<LoginForm>({
    resolver: zodResolver(loginSchema),
  });

  const onSubmit = async (values: LoginForm) => {
    setErrorMsg(null);
    try {
      const tokens = await apiFetch<TokenResponse>("/auth/login", {
        method: "POST",
        body: JSON.stringify(values),
      });
      await applyTokenResponse(tokens);
      router.push("/documents");
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : "Sign in failed");
    }
  };

  const handleDemo = async () => {
    setErrorMsg(null);
    setDemoLoading(true);
    try {
      const tokens = await apiFetch<TokenResponse>("/auth/demo", { method: "POST" });
      await applyTokenResponse(tokens);
      router.push("/documents");
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : "Demo launch failed");
    } finally {
      setDemoLoading(false);
    }
  };

  return (
    <div className="relative min-h-screen flex items-center justify-center bg-slate-50 px-4">
      <div className="absolute right-4 top-4">
        <ThemeToggle />
      </div>
      <div className="w-full max-w-md bg-white border border-slate-200 rounded-2xl shadow-sm p-8 space-y-6">
        <div className="space-y-1">
          <div className="flex items-center gap-2">
            <span className="h-8 w-8 rounded-lg bg-indigo-600 text-white flex items-center justify-center text-xs font-bold">
              DF
            </span>
            <h1 className="text-xl font-semibold text-slate-900">Sign in to DocFlow</h1>
          </div>
          <p className="text-sm text-slate-500">
            AI invoice extraction, human review, webhooks &amp; hybrid RAG Q&amp;A.
          </p>
        </div>

        {errorMsg && (
          <div className="rounded-lg bg-red-50 border border-red-200 px-3 py-2 text-sm text-red-700">
            {errorMsg}
          </div>
        )}

        <form onSubmit={handleSubmit(onSubmit)} className="space-y-4">
          <div>
            <label htmlFor="email" className="block text-sm font-medium text-slate-700 mb-1">
              Email
            </label>
            <input
              id="email"
              type="email"
              {...register("email")}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500"
              placeholder="finance@company.com"
            />
            {errors.email && (
              <p className="text-xs text-red-600 mt-1">{errors.email.message}</p>
            )}
          </div>

          <div>
            <label htmlFor="password" className="block text-sm font-medium text-slate-700 mb-1">
              Password
            </label>
            <input
              id="password"
              type="password"
              {...register("password")}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500"
            />
            {errors.password && (
              <p className="text-xs text-red-600 mt-1">{errors.password.message}</p>
            )}
          </div>

          <button
            type="submit"
            disabled={isSubmitting}
            className="w-full rounded-lg bg-indigo-600 text-white py-2 text-sm font-medium hover:bg-indigo-700 disabled:opacity-50"
          >
            {isSubmitting ? "Signing in..." : "Sign in"}
          </button>
        </form>

        <div className="space-y-2.5 pt-2 border-t border-slate-100">
          {process.env.NEXT_PUBLIC_DEMO_MODE !== "false" && (
            <button
              type="button"
              onClick={handleDemo}
              disabled={demoLoading}
              className="w-full inline-flex items-center justify-center gap-2 rounded-lg bg-emerald-600 text-white py-2 text-sm font-medium hover:bg-emerald-700 disabled:opacity-50"
            >
              <Sparkles className="h-4 w-4" />
              {demoLoading ? "Creating sandbox..." : "Launch Demo Workspace (Free)"}
            </button>
          )}

          <a
            href={`${getApiBaseUrl()}/auth/google`}
            className="w-full inline-flex items-center justify-center rounded-lg border border-slate-300 bg-white py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
          >
            Continue with Google
          </a>
        </div>

        <p className="text-center text-sm text-slate-500">
          Need a workspace?{" "}
          <Link href="/register" className="text-indigo-600 font-medium hover:underline">
            Create account
          </Link>
        </p>
      </div>
    </div>
  );
}
