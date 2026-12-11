"use client";

import React from "react";
import { useQuery } from "@tanstack/react-query";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { AppShell } from "@/components/AppShell";
import { apiFetch } from "@/lib/api";
import type { AccuracySummary, MonthlySpendItem, VendorSpendItem } from "@/lib/types";
import { formatCurrency } from "@/lib/utils";

export default function AnalyticsPage() {
  const vendorQuery = useQuery({
    queryKey: ["analytics-vendors"],
    queryFn: () => apiFetch<VendorSpendItem[]>("/analytics/spend-by-vendor"),
  });

  const monthlyQuery = useQuery({
    queryKey: ["analytics-monthly"],
    queryFn: () => apiFetch<MonthlySpendItem[]>("/analytics/monthly-spend"),
  });

  const accuracyQuery = useQuery({
    queryKey: ["analytics-accuracy"],
    queryFn: () => apiFetch<AccuracySummary>("/analytics/accuracy"),
  });

  const acc = accuracyQuery.data;
  const spendByCurrency = (vendorQuery.data || []).reduce<Record<string, number>>((accMap, item) => {
    const cur = item.currency || "USD";
    accMap[cur] = (accMap[cur] || 0) + item.total_spend;
    return accMap;
  }, {});
  const currencyEntries = Object.entries(spendByCurrency);

  return (
    <AppShell>
      <div className="space-y-6">
        <div>
          <h1 className="text-2xl font-semibold text-slate-900">Analytics</h1>
          <p className="text-sm text-slate-500">
            Powered by PostgreSQL CTEs and window functions over approved extractions &amp;
            reviewer corrections.
          </p>
        </div>

        {/* KPI Cards */}
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
          <div className="bg-white border border-slate-200 rounded-xl p-4">
            <div className="text-xs text-slate-500">Approved Spend</div>
            <div className="text-xl font-semibold text-slate-900 mt-1 space-y-0.5">
              {currencyEntries.length > 0 ? (
                currencyEntries.map(([cur, amt]) => (
                  <div key={cur}>{formatCurrency(amt, cur)}</div>
                ))
              ) : (
                <div>{formatCurrency(0)}</div>
              )}
            </div>
          </div>
          <div className="bg-white border border-slate-200 rounded-xl p-4">
            <div className="text-xs text-slate-500">Approved / Total Docs</div>
            <div className="text-2xl font-semibold text-slate-900 mt-1">
              {acc ? `${acc.approved_documents} / ${acc.total_documents}` : "—"}
            </div>
          </div>
          <div className="bg-white border border-slate-200 rounded-xl p-4">
            <div className="text-xs text-slate-500">Field Accuracy (from Corrections)</div>
            <div className="text-2xl font-semibold text-emerald-700 mt-1">
              {acc ? `${acc.overall_field_accuracy_pct}%` : "—"}
            </div>
          </div>
          <div className="bg-white border border-slate-200 rounded-xl p-4">
            <div className="text-xs text-slate-500">Avg Latency · Total LLM Cost</div>
            <div className="text-lg font-semibold text-slate-900 mt-1">
              {acc ? `${acc.avg_latency_ms} ms · $${acc.total_cost_usd.toFixed(4)}` : "—"}
            </div>
          </div>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          {/* Spend by Vendor */}
          <div className="bg-white border border-slate-200 rounded-xl p-5">
            <h2 className="text-sm font-semibold text-slate-800 mb-4">Top Vendors by Spend</h2>
            <div className="h-72">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={vendorQuery.data || []}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="vendor" tick={{ fontSize: 11 }} />
                  <YAxis tick={{ fontSize: 11 }} />
                  <Tooltip />
                  <Bar dataKey="total_spend" fill="#4f46e5" radius={[6, 6, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>

          {/* Monthly Spend */}
          <div className="bg-white border border-slate-200 rounded-xl p-5">
            <h2 className="text-sm font-semibold text-slate-800 mb-4">
              Monthly &amp; Cumulative Spend
            </h2>
            <div className="h-72">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={monthlyQuery.data || []}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="month" tick={{ fontSize: 11 }} />
                  <YAxis tick={{ fontSize: 11 }} />
                  <Tooltip />
                  <Line type="monotone" dataKey="monthly_spend" stroke="#10b981" strokeWidth={2} />
                  <Line
                    type="monotone"
                    dataKey="cumulative_spend"
                    stroke="#6366f1"
                    strokeWidth={2}
                    strokeDasharray="4 4"
                  />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </div>
        </div>

        {/* Accuracy Trend */}
        <div className="bg-white border border-slate-200 rounded-xl p-5">
          <h2 className="text-sm font-semibold text-slate-800 mb-4">
            Field Accuracy Over Time (Rolling 7-Day Window)
          </h2>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={acc?.series || []}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="bucket_date" tick={{ fontSize: 11 }} />
                <YAxis domain={[0, 100]} tick={{ fontSize: 11 }} />
                <Tooltip />
                <Line
                  type="monotone"
                  dataKey="estimated_field_accuracy_pct"
                  stroke="#0ea5e9"
                  strokeWidth={2}
                />
                <Line
                  type="monotone"
                  dataKey="rolling_avg_accuracy_pct"
                  stroke="#10b981"
                  strokeWidth={2}
                />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>
    </AppShell>
  );
}
