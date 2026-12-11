"use client";

import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { KeyRound, Play, Plus, Trash2, Webhook } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { apiFetch } from "@/lib/api";
import type { ApiKeyItem, WebhookDelivery, WebhookEndpoint } from "@/lib/types";

export default function SettingsPage() {
  const queryClient = useQueryClient();

  const [webhookUrl, setWebhookUrl] = useState("");
  const [createdSecret, setCreatedSecret] = useState<string | null>(null);
  const [selectedWebhookId, setSelectedWebhookId] = useState<string | null>(null);

  const [keyName, setKeyName] = useState("");
  const [createdApiKey, setCreatedApiKey] = useState<string | null>(null);

  const webhooksQuery = useQuery({
    queryKey: ["webhooks"],
    queryFn: () => apiFetch<WebhookEndpoint[]>("/webhooks"),
  });

  const deliveriesQuery = useQuery({
    queryKey: ["webhook-deliveries", selectedWebhookId],
    queryFn: () => apiFetch<WebhookDelivery[]>(`/webhooks/${selectedWebhookId}/deliveries`),
    enabled: Boolean(selectedWebhookId),
  });

  const keysQuery = useQuery({
    queryKey: ["api-keys"],
    queryFn: () => apiFetch<ApiKeyItem[]>("/api-keys"),
  });

  const createWebhook = useMutation({
    mutationFn: () =>
      apiFetch<WebhookEndpoint>("/webhooks", {
        method: "POST",
        body: JSON.stringify({ url: webhookUrl }),
      }),
    onSuccess: (ep) => {
      setWebhookUrl("");
      if (ep.secret) setCreatedSecret(ep.secret);
      void queryClient.invalidateQueries({ queryKey: ["webhooks"] });
    },
  });

  const testWebhook = useMutation({
    mutationFn: (id: string) => apiFetch(`/webhooks/${id}/test`, { method: "POST" }),
    onSuccess: (_res, id) => {
      setSelectedWebhookId(id);
      void queryClient.invalidateQueries({ queryKey: ["webhook-deliveries", id] });
    },
  });

  const deleteWebhook = useMutation({
    mutationFn: (id: string) => apiFetch(`/webhooks/${id}`, { method: "DELETE" }),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["webhooks"] }),
  });

  const createKey = useMutation({
    mutationFn: () =>
      apiFetch<ApiKeyItem>("/api-keys", {
        method: "POST",
        body: JSON.stringify({ name: keyName, role: "admin" }),
      }),
    onSuccess: (res) => {
      setKeyName("");
      if (res.raw_key) setCreatedApiKey(res.raw_key);
      void queryClient.invalidateQueries({ queryKey: ["api-keys"] });
    },
  });

  const revokeKey = useMutation({
    mutationFn: (id: string) => apiFetch(`/api-keys/${id}`, { method: "DELETE" }),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["api-keys"] }),
  });

  return (
    <AppShell>
      <div className="space-y-8">
        <div>
          <h1 className="text-2xl font-semibold text-slate-900">Workspace Settings</h1>
          <p className="text-sm text-slate-500">
            Configure HMAC-signed webhooks for ERP integration and machine API keys.
          </p>
        </div>

        {/* Webhooks Section */}
        <section className="bg-white border border-slate-200 rounded-xl p-6 space-y-4">
          <div className="flex items-center gap-2">
            <Webhook className="h-5 w-5 text-indigo-600" />
            <h2 className="text-lg font-semibold text-slate-900">Outgoing Webhooks</h2>
          </div>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              if (webhookUrl) createWebhook.mutate();
            }}
            className="flex flex-col sm:flex-row gap-2"
          >
            <input
              type="url"
              required
              value={webhookUrl}
              onChange={(e) => setWebhookUrl(e.target.value)}
              placeholder="https://erp.company.com/webhooks/docflow"
              className="flex-1 rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <button
              type="submit"
              disabled={createWebhook.isPending}
              className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700"
            >
              <Plus className="h-4 w-4" />
              Add endpoint
            </button>
          </form>

          {createdSecret && (
            <div className="rounded-lg bg-emerald-50 border border-emerald-200 p-3 text-xs text-emerald-900">
              Signing secret (save once): <code className="font-mono">{createdSecret}</code>
            </div>
          )}

          <div className="space-y-2">
            {(webhooksQuery.data || []).map((ep) => (
              <div
                key={ep.id}
                className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200 px-4 py-3 text-sm"
              >
                <div>
                  <div className="font-medium text-slate-800">{ep.url}</div>
                  <div className="text-xs text-slate-500">Events: {ep.events.join(", ")}</div>
                </div>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => setSelectedWebhookId(ep.id)}
                    className="px-2.5 py-1 rounded border border-slate-200 text-xs text-slate-700 hover:bg-slate-50"
                  >
                    Logs
                  </button>
                  <button
                    type="button"
                    onClick={() => testWebhook.mutate(ep.id)}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded border border-indigo-200 bg-indigo-50 text-xs text-indigo-700"
                  >
                    <Play className="h-3 w-3" />
                    Test
                  </button>
                  <button
                    type="button"
                    onClick={() => deleteWebhook.mutate(ep.id)}
                    className="p-1.5 rounded border border-slate-200 text-rose-600 hover:bg-rose-50"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>
            ))}
          </div>

          {selectedWebhookId && (
            <div className="pt-3 border-t border-slate-100 space-y-2">
              <h3 className="text-xs font-semibold uppercase text-slate-500">
                Recent Delivery Attempts
              </h3>
              <div className="overflow-x-auto border border-slate-200 rounded-lg">
                <table className="w-full text-xs text-left">
                  <thead className="bg-slate-50 border-b border-slate-200 text-slate-500">
                    <tr>
                      <th className="px-3 py-2">Event</th>
                      <th className="px-3 py-2">Status</th>
                      <th className="px-3 py-2">Attempts</th>
                      <th className="px-3 py-2">HTTP</th>
                      <th className="px-3 py-2">Error</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {(deliveriesQuery.data || []).map((d) => (
                      <tr key={d.id}>
                        <td className="px-3 py-2 font-mono">{d.event_type}</td>
                        <td className="px-3 py-2 capitalize">{d.status}</td>
                        <td className="px-3 py-2">{d.attempts}</td>
                        <td className="px-3 py-2">{d.response_code ?? "—"}</td>
                        <td className="px-3 py-2 text-rose-600">{d.last_error ?? "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </section>

        {/* API Keys Section */}
        <section className="bg-white border border-slate-200 rounded-xl p-6 space-y-4">
          <div className="flex items-center gap-2">
            <KeyRound className="h-5 w-5 text-emerald-600" />
            <h2 className="text-lg font-semibold text-slate-900">API Keys</h2>
          </div>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              if (keyName) createKey.mutate();
            }}
            className="flex flex-col sm:flex-row gap-2"
          >
            <input
              required
              value={keyName}
              onChange={(e) => setKeyName(e.target.value)}
              placeholder="Key name (e.g. Tally Sync)"
              className="flex-1 rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <button
              type="submit"
              disabled={createKey.isPending}
              className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800"
            >
              <Plus className="h-4 w-4" />
              Create API key
            </button>
          </form>

          {createdApiKey && (
            <div className="rounded-lg bg-emerald-50 border border-emerald-200 p-3 text-xs text-emerald-900">
              API key created (shown once): <code className="font-mono">{createdApiKey}</code>
            </div>
          )}

          <div className="space-y-2">
            {(keysQuery.data || []).map((k) => (
              <div
                key={k.id}
                className="flex items-center justify-between rounded-lg border border-slate-200 px-4 py-2.5 text-sm"
              >
                <div>
                  <div className="font-medium text-slate-800">
                    {k.name}{" "}
                    <span className="text-xs font-mono text-slate-500">({k.prefix}...)</span>
                  </div>
                  <div className="text-xs text-slate-500">
                    Role: {k.role} · {k.revoked_at ? "Revoked" : "Active"}
                  </div>
                </div>
                {!k.revoked_at && (
                  <button
                    type="button"
                    onClick={() => revokeKey.mutate(k.id)}
                    className="px-2.5 py-1 rounded border border-rose-200 text-xs text-rose-700 hover:bg-rose-50"
                  >
                    Revoke
                  </button>
                )}
              </div>
            ))}
          </div>
        </section>
      </div>
    </AppShell>
  );
}
