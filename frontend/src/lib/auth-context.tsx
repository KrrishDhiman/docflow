"use client";

import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { apiFetch, clearStoredTokens, getStoredTokens, setStoredTokens } from "@/lib/api";
import type { MeResponse, TokenResponse } from "@/lib/types";

interface AuthContextValue {
  me: MeResponse | null;
  loading: boolean;
  refreshMe: () => Promise<void>;
  applyTokenResponse: (tokens: TokenResponse) => Promise<void>;
  logout: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const queryClient = useQueryClient();
  const [me, setMe] = useState<MeResponse | null>(null);
  const [loading, setLoading] = useState(true);

  const refreshMe = useCallback(async () => {
    const { access } = getStoredTokens();
    if (!access) {
      setMe(null);
      setLoading(false);
      return;
    }
    try {
      const profile = await apiFetch<MeResponse>("/me");
      setMe(profile);
    } catch {
      clearStoredTokens();
      setMe(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    const init = async () => {
      const { access } = getStoredTokens();
      if (!access) {
        if (active) {
          setMe(null);
          setLoading(false);
        }
        return;
      }
      try {
        const profile = await apiFetch<MeResponse>("/me");
        if (active) setMe(profile);
      } catch {
        clearStoredTokens();
        if (active) setMe(null);
      } finally {
        if (active) setLoading(false);
      }
    };
    void init();
    return () => {
      active = false;
    };
  }, []);

  const applyTokenResponse = useCallback(
    async (tokens: TokenResponse) => {
      // Drop anything cached for the previous account before showing the new one.
      queryClient.clear();
      setStoredTokens(tokens.access_token, tokens.refresh_token);
      await refreshMe();
    },
    [refreshMe, queryClient],
  );

  const logout = useCallback(() => {
    clearStoredTokens();
    queryClient.clear();
    setMe(null);
  }, [queryClient]);

  return (
    <AuthContext.Provider value={{ me, loading, refreshMe, applyTokenResponse, logout }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return ctx;
}
