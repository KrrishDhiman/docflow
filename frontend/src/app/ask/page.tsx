"use client";

import React, { useState } from "react";
import Link from "next/link";
import { Database, Search, Send, Sparkles } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { apiFetch, getApiBaseUrl, getStoredTokens } from "@/lib/api";
import type { Citation, SearchHit } from "@/lib/types";

export default function AskAndSearchPage() {
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState("");
  const [route, setRoute] = useState<string | null>(null);
  const [sqlQuery, setSqlQuery] = useState<string | null>(null);
  const [citations, setCitations] = useState<Citation[]>([]);
  const [asking, setAsking] = useState(false);

  const [searchQuery, setSearchQuery] = useState("");
  const [searchMode, setSearchMode] = useState<"hybrid_rerank" | "hybrid" | "vector" | "fts">(
    "hybrid_rerank",
  );
  const [hits, setHits] = useState<SearchHit[]>([]);
  const [searching, setSearching] = useState(false);

  const handleAsk = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!question.trim()) return;
    setAsking(true);
    setAnswer("");
    setRoute(null);
    setSqlQuery(null);
    setCitations([]);

    try {
      const { access } = getStoredTokens();
      const res = await fetch(`${getApiBaseUrl()}/ask`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...(access ? { Authorization: `Bearer ${access}` } : {}),
        },
        body: JSON.stringify({ question, stream: true }),
      });
      if (!res.body) return;
      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      let currentEvent = "message";

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split("\n");
        buffer = lines.pop() || "";

        for (const rawLine of lines) {
          const line = rawLine.trim();
          if (line.startsWith("event:")) {
            currentEvent = line.slice(6).trim();
          } else if (line.startsWith("data:")) {
            const payloadStr = line.slice(5).trim();
            if (!payloadStr) continue;
            const parsed = JSON.parse(payloadStr);
            if (currentEvent === "meta") {
              setRoute(parsed.route || null);
              setSqlQuery(parsed.sql_query || null);
            } else if (currentEvent === "token") {
              setAnswer((prev) => prev + (parsed.token || ""));
            } else if (currentEvent === "citations") {
              setCitations(parsed.citations || []);
            }
          }
        }
      }
    } finally {
      setAsking(false);
    }
  };

  const handleSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!searchQuery.trim()) return;
    setSearching(true);
    try {
      const res = await apiFetch<{ hits: SearchHit[] }>(
        `/search?q=${encodeURIComponent(searchQuery)}&mode=${searchMode}`,
      );
      setHits(res.hits);
    } finally {
      setSearching(false);
    }
  };

  return (
    <AppShell>
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Left: Ask Agent */}
        <section className="bg-white border border-slate-200 rounded-xl p-6 space-y-4">
          <div className="space-y-1">
            <h1 className="text-lg font-semibold text-slate-900 flex items-center gap-2">
              <Sparkles className="h-5 w-5 text-indigo-600" />
              Ask DocFlow (SQL + Hybrid RAG)
            </h1>
            <p className="text-xs text-slate-500">
              Totals &amp; counts automatically route to read-only SQL; text queries run hybrid
              pgvector + FTS with citations.
            </p>
          </div>

          <form onSubmit={handleAsk} className="flex gap-2">
            <input
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              placeholder="e.g., How much did we pay Acme in March?"
              className="flex-1 rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <button
              type="submit"
              disabled={asking}
              className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
            >
              <Send className="h-4 w-4" />
              Ask
            </button>
          </form>

          {route && (
            <div className="flex items-center gap-2 text-xs">
              <span className="inline-flex items-center gap-1 rounded-full bg-indigo-50 border border-indigo-200 px-2.5 py-0.5 font-medium text-indigo-700">
                <Database className="h-3 w-3" />
                Tool used: {route}
              </span>
            </div>
          )}

          {answer && (
            <div className="rounded-lg bg-slate-50 border border-slate-200 p-4 text-sm text-slate-800 whitespace-pre-wrap">
              {answer}
            </div>
          )}

          {sqlQuery && (
            <details className="text-xs">
              <summary className="cursor-pointer font-medium text-slate-600">
                Inspect read-only SQL query
              </summary>
              <pre className="mt-2 rounded-lg bg-slate-900 text-slate-100 p-3 overflow-x-auto">
                {sqlQuery}
              </pre>
            </details>
          )}

          {citations.length > 0 && (
            <div className="space-y-2">
              <h2 className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                Citations ({citations.length})
              </h2>
              <div className="space-y-2">
                {citations.map((c, idx) => (
                  <Link
                    key={`${c.document_id}-${idx}`}
                    href={`/documents/${c.document_id}?page=${c.page}`}
                    className="block rounded-lg border border-slate-200 p-3 hover:border-indigo-400 transition-colors"
                  >
                    <div className="flex items-center justify-between text-xs font-medium text-indigo-700">
                      <span>{c.filename}</span>
                      <span>Page {c.page}</span>
                    </div>
                    <p className="text-xs text-slate-600 mt-1 line-clamp-2">{c.quote}</p>
                  </Link>
                ))}
              </div>
            </div>
          )}
        </section>

        {/* Right: Hybrid Search Explorer */}
        <section className="bg-white border border-slate-200 rounded-xl p-6 space-y-4">
          <div className="space-y-1">
            <h2 className="text-lg font-semibold text-slate-900 flex items-center gap-2">
              <Search className="h-5 w-5 text-emerald-600" />
              Hybrid Document Search
            </h2>
            <p className="text-xs text-slate-500">
              Combines pgvector cosine similarity and Postgres tsvector full-text search via RRF.
            </p>
          </div>

          <form onSubmit={handleSearch} className="flex flex-col sm:flex-row gap-2">
            <input
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search invoice numbers or descriptions (e.g. INV-2043)"
              className="flex-1 rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <select
              value={searchMode}
              onChange={(e) =>
                setSearchMode(e.target.value as "hybrid_rerank" | "hybrid" | "vector" | "fts")
              }
              className="rounded-lg border border-slate-300 px-2.5 py-2 text-xs bg-white"
            >
              <option value="hybrid_rerank">Hybrid + Rerank</option>
              <option value="hybrid">Hybrid (RRF)</option>
              <option value="vector">Vector only</option>
              <option value="fts">Full-text only</option>
            </select>
            <button
              type="submit"
              disabled={searching}
              className="rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
            >
              Search
            </button>
          </form>

          <div className="space-y-2.5">
            {hits.map((h) => (
              <Link
                key={h.chunk_id}
                href={`/documents/${h.document_id}?page=${h.page}`}
                className="block rounded-lg border border-slate-200 p-3 hover:border-emerald-400 transition-colors"
              >
                <div className="flex items-center justify-between text-xs">
                  <span className="font-semibold text-slate-800">
                    {h.filename} · Page {h.page}
                  </span>
                  <span className="font-mono text-emerald-700">score {h.score.toFixed(4)}</span>
                </div>
                <p className="text-xs text-slate-600 mt-1 line-clamp-3">{h.text}</p>
              </Link>
            ))}
            {hits.length === 0 && (
              <p className="text-xs text-slate-400 py-8 text-center">
                Enter a keyword, vendor name, or invoice ID to inspect ranked document chunks.
              </p>
            )}
          </div>
        </section>
      </div>
    </AppShell>
  );
}
