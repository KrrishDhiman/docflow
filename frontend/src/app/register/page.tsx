"use client";

import { ThemeToggle } from "@/components/ThemeToggle";
import React, { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { ApiError, apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type { TokenResponse } from "@/lib/types";

const registerSchema = z.object({
  full_name: z.string().min(1, "Full name is required"),
  tenant_name: z.string().min(2, "Company/Workspace name is required"),
  email: z.email("Enter a valid email"),
  password: z.string().min(8, "Password must be at least 8 characters"),
});

type RegisterForm = z.infer<typeof registerSchema>;

export default function RegisterPage() {
  const router = useRouter();
  const { applyTokenResponse } = useAuth();
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<RegisterForm>({
    resolver: zodResolver(registerSchema),
  });

  const onSubmit = async (values: RegisterForm) => {
    setErrorMsg(null);
    try {
      const tokens = await apiFetch<TokenResponse>("/auth/register", {
        method: "POST",
        body: JSON.stringify(values),
      });
      await applyTokenResponse(tokens);
      router.push("/documents");
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : "Registration failed");
    }
  };

  return (
    <div className="relative min-h-screen flex items-center justify-center bg-slate-50 px-4">
      <div className="absolute right-4 top-4">
        <ThemeToggle />
      </div>
      <div className="w-full max-w-md bg-white border border-slate-200 rounded-2xl shadow-sm p-8 space-y-6">
        <div className="space-y-1">
          <h1 className="text-xl font-semibold text-slate-900">Create DocFlow workspace</h1>
          <p className="text-sm text-slate-500">
            Every workspace is isolated with Postgres Row-Level Security.
          </p>
        </div>

        {errorMsg && (
          <div className="rounded-lg bg-red-50 border border-red-200 px-3 py-2 text-sm text-red-700">
            {errorMsg}
          </div>
        )}

        <form onSubmit={handleSubmit(onSubmit)} className="space-y-4">
          <div>
            <label htmlFor="full_name" className="block text-sm font-medium text-slate-700 mb-1">
              Full name
            </label>
            <input
              id="full_name"
              {...register("full_name")}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              placeholder="Krrish Dhiman"
            />
            {errors.full_name && (
              <p className="text-xs text-red-600 mt-1">{errors.full_name.message}</p>
            )}
          </div>

          <div>
            <label htmlFor="tenant_name" className="block text-sm font-medium text-slate-700 mb-1">
              Workspace name
            </label>
            <input
              id="tenant_name"
              {...register("tenant_name")}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              placeholder="Acme Finance"
            />
            {errors.tenant_name && (
              <p className="text-xs text-red-600 mt-1">{errors.tenant_name.message}</p>
            )}
          </div>

          <div>
            <label htmlFor="email" className="block text-sm font-medium text-slate-700 mb-1">
              Work email
            </label>
            <input
              id="email"
              type="email"
              {...register("email")}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              placeholder="krrish@acme.com"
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
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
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
            {isSubmitting ? "Creating workspace..." : "Create workspace"}
          </button>
        </form>

        <p className="text-center text-sm text-slate-500">
          Already have an account?{" "}
          <Link href="/login" className="text-indigo-600 font-medium hover:underline">
            Sign in
          </Link>
        </p>
      </div>
    </div>
  );
}
