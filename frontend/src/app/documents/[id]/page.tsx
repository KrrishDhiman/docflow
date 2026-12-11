"use client";

import React, { Suspense, useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useParams, useSearchParams } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertCircle,
  ArrowLeft,
  CheckCircle2,
  Download,
  Keyboard,
  Plus,
  RefreshCw,
  Trash2,
  XCircle,
} from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { PdfHighlightViewer } from "@/components/PdfHighlightViewer";
import { apiFetch, getApiBaseUrl, getStoredTokens } from "@/lib/api";
import type { DocumentItem, Extraction, LineItem } from "@/lib/types";
import { cn } from "@/lib/utils";

interface FileUrlPayload {
  document_id: string;
  url: string;
  mime_type: string;
  page_count: number;
  page_image_urls: string[];
}

function ConfidencePill({ score }: { score?: number }) {
  if (score === undefined) return null;
  const pct = Math.round(score * 100);
  const cls =
    score >= 0.85
      ? "bg-emerald-50 text-emerald-700 border-emerald-200"
      : score >= 0.65
        ? "bg-amber-50 text-amber-700 border-amber-200"
        : "bg-red-50 text-red-700 border-red-200";
  return (
    <span className={cn("text-[11px] font-mono px-1.5 py-0.5 rounded border", cls)}>
      {pct}%
    </span>
  );
}

function ExtractionEditor({
  ext,
  docId,
  onActiveFieldChange,
  onFeedback,
}: {
  ext: Extraction;
  docId: string;
  onActiveFieldChange: (field: string | null) => void;
  onFeedback: (msg: string) => void;
}) {
  const queryClient = useQueryClient();
  const [vendor, setVendor] = useState(String(ext.fields.vendor ?? ""));
  const [invoiceNumber, setInvoiceNumber] = useState(String(ext.fields.invoice_number ?? ""));
  const [date, setDate] = useState(String(ext.fields.date ?? ""));
  const [currency, setCurrency] = useState(String(ext.fields.currency ?? "USD"));
  const [subtotal, setSubtotal] = useState(Number(ext.fields.subtotal ?? 0));
  const [tax, setTax] = useState(Number(ext.fields.tax ?? 0));
  const [total, setTotal] = useState(Number(ext.fields.total ?? 0));
  const [lineItems, setLineItems] = useState<LineItem[]>(
    ext.fields.line_items || ext.line_items || [],
  );

  const fieldRefs = useRef<Record<string, HTMLInputElement | null>>({});

  const buildPatchPayload = useCallback(
    () => ({
      vendor,
      invoice_number: invoiceNumber,
      date,
      currency,
      subtotal: Number(subtotal),
      tax: Number(tax),
      total: Number(total),
      line_items: lineItems.map((li) => ({
        description: li.description || "Item",
        quantity: Number(li.quantity),
        unit_price: Number(li.unit_price),
        amount: Number(li.amount),
      })),
    }),
    [vendor, invoiceNumber, date, currency, subtotal, tax, total, lineItems],
  );

  const saveMutation = useMutation({
    mutationFn: () =>
      apiFetch<Extraction>(`/extractions/${ext.id}`, {
        method: "PATCH",
        body: JSON.stringify(buildPatchPayload()),
      }),
    onSuccess: () => {
      onFeedback("Edits saved and field corrections recorded.");
      void queryClient.invalidateQueries({ queryKey: ["extraction", docId] });
    },
  });

  const approveMutation = useMutation({
    mutationFn: () =>
      apiFetch<Extraction>(`/extractions/${ext.id}/approve`, {
        method: "POST",
        body: JSON.stringify({ edits: buildPatchPayload() }),
      }),
    onSuccess: () => {
      onFeedback("Document approved and webhook dispatched.");
      void queryClient.invalidateQueries({ queryKey: ["document", docId] });
      void queryClient.invalidateQueries({ queryKey: ["extraction", docId] });
    },
  });

  const rejectMutation = useMutation({
    mutationFn: () =>
      apiFetch<Extraction>(`/extractions/${ext.id}/reject`, {
        method: "POST",
        body: JSON.stringify({ reason: "Rejected during human review" }),
      }),
    onSuccess: () => {
      onFeedback("Document rejected.");
      void queryClient.invalidateQueries({ queryKey: ["document", docId] });
      void queryClient.invalidateQueries({ queryKey: ["extraction", docId] });
    },
  });

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
        e.preventDefault();
        approveMutation.mutate();
      }
      if (e.altKey && e.key.toLowerCase() === "n") {
        e.preventDefault();
        const entries = Object.entries(ext.confidences).sort((a, b) => a[1] - b[1]);
        const target = entries[0]?.[0];
        if (target && fieldRefs.current[target]) {
          onActiveFieldChange(target);
          fieldRefs.current[target]?.focus();
        }
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [ext.confidences, approveMutation, onActiveFieldChange]);

  return (
    <>
      <div className="space-y-4">
        {ext.validation_errors.length > 0 && (
          <div className="rounded-lg bg-amber-50 border border-amber-200 p-3 text-xs text-amber-900 space-y-1">
            <div className="font-semibold flex items-center gap-1.5">
              <AlertCircle className="h-4 w-4 text-amber-600" />
              Validation checks flagged issues:
            </div>
            <ul className="list-disc pl-5 space-y-0.5">
              {ext.validation_errors.map((err, i) => (
                <li key={i}>{err}</li>
              ))}
            </ul>
          </div>
        )}

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div>
            <div className="flex items-center justify-between mb-1">
              <label className="text-xs font-medium text-slate-700">Vendor</label>
              <ConfidencePill score={ext.confidences.vendor} />
            </div>
            <input
              ref={(el) => {
                fieldRefs.current.vendor = el;
              }}
              onFocus={() => onActiveFieldChange("vendor")}
              value={vendor}
              onChange={(e) => setVendor(e.target.value)}
              className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
            />
          </div>

          <div>
            <div className="flex items-center justify-between mb-1">
              <label className="text-xs font-medium text-slate-700">Invoice #</label>
              <ConfidencePill score={ext.confidences.invoice_number} />
            </div>
            <input
              ref={(el) => {
                fieldRefs.current.invoice_number = el;
              }}
              onFocus={() => onActiveFieldChange("invoice_number")}
              value={invoiceNumber}
              onChange={(e) => setInvoiceNumber(e.target.value)}
              className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
            />
          </div>

          <div>
            <div className="flex items-center justify-between mb-1">
              <label className="text-xs font-medium text-slate-700">Date</label>
              <ConfidencePill score={ext.confidences.date} />
            </div>
            <input
              ref={(el) => {
                fieldRefs.current.date = el;
              }}
              onFocus={() => onActiveFieldChange("date")}
              value={date}
              onChange={(e) => setDate(e.target.value)}
              className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
            />
          </div>

          <div>
            <div className="flex items-center justify-between mb-1">
              <label className="text-xs font-medium text-slate-700">Currency</label>
              <ConfidencePill score={ext.confidences.currency} />
            </div>
            <input
              ref={(el) => {
                fieldRefs.current.currency = el;
              }}
              onFocus={() => onActiveFieldChange("currency")}
              value={currency}
              onChange={(e) => setCurrency(e.target.value)}
              className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
            />
          </div>

          <div>
            <div className="flex items-center justify-between mb-1">
              <label className="text-xs font-medium text-slate-700">Subtotal</label>
              <ConfidencePill score={ext.confidences.subtotal} />
            </div>
            <input
              type="number"
              step="0.01"
              ref={(el) => {
                fieldRefs.current.subtotal = el;
              }}
              onFocus={() => onActiveFieldChange("subtotal")}
              value={subtotal}
              onChange={(e) => setSubtotal(Number(e.target.value))}
              className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
            />
          </div>

          <div>
            <div className="flex items-center justify-between mb-1">
              <label className="text-xs font-medium text-slate-700">Tax</label>
              <ConfidencePill score={ext.confidences.tax} />
            </div>
            <input
              type="number"
              step="0.01"
              ref={(el) => {
                fieldRefs.current.tax = el;
              }}
              onFocus={() => onActiveFieldChange("tax")}
              value={tax}
              onChange={(e) => setTax(Number(e.target.value))}
              className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
            />
          </div>

          <div className="sm:col-span-2">
            <div className="flex items-center justify-between mb-1">
              <label className="text-xs font-medium text-slate-700">Total</label>
              <ConfidencePill score={ext.confidences.total} />
            </div>
            <input
              type="number"
              step="0.01"
              ref={(el) => {
                fieldRefs.current.total = el;
              }}
              onFocus={() => onActiveFieldChange("total")}
              value={total}
              onChange={(e) => setTotal(Number(e.target.value))}
              className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm font-semibold"
            />
          </div>
        </div>

        <div className="space-y-2">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wide text-slate-600">
              Line items ({lineItems.length})
            </span>
            <button
              type="button"
              onClick={() =>
                setLineItems((prev) => [
                  ...prev,
                  { description: "New item", quantity: 1, unit_price: 0, amount: 0 },
                ])
              }
              className="inline-flex items-center gap-1 text-xs text-indigo-600 font-medium hover:underline"
            >
              <Plus className="h-3.5 w-3.5" />
              Add row
            </button>
          </div>
          <div className="border border-slate-200 rounded-lg overflow-hidden">
            <table className="w-full text-xs">
              <thead className="bg-slate-50 border-b border-slate-200 text-slate-500">
                <tr>
                  <th className="px-2 py-1.5 text-left">Description</th>
                  <th className="px-2 py-1.5 w-14">Qty</th>
                  <th className="px-2 py-1.5 w-20">Unit</th>
                  <th className="px-2 py-1.5 w-20">Amount</th>
                  <th className="px-2 py-1.5 w-8" />
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {lineItems.map((item, idx) => (
                  <tr key={idx}>
                    <td className="p-1.5">
                      <input
                        value={item.description}
                        onChange={(e) => {
                          const copy = [...lineItems];
                          copy[idx] = { ...copy[idx], description: e.target.value };
                          setLineItems(copy);
                        }}
                        className="w-full rounded border border-slate-200 px-2 py-1"
                      />
                    </td>
                    <td className="p-1.5">
                      <input
                        type="number"
                        value={item.quantity}
                        onChange={(e) => {
                          const copy = [...lineItems];
                          copy[idx] = { ...copy[idx], quantity: Number(e.target.value) };
                          setLineItems(copy);
                        }}
                        className="w-full rounded border border-slate-200 px-1.5 py-1"
                      />
                    </td>
                    <td className="p-1.5">
                      <input
                        type="number"
                        step="0.01"
                        value={item.unit_price}
                        onChange={(e) => {
                          const copy = [...lineItems];
                          copy[idx] = { ...copy[idx], unit_price: Number(e.target.value) };
                          setLineItems(copy);
                        }}
                        className="w-full rounded border border-slate-200 px-1.5 py-1"
                      />
                    </td>
                    <td className="p-1.5">
                      <input
                        type="number"
                        step="0.01"
                        value={item.amount}
                        onChange={(e) => {
                          const copy = [...lineItems];
                          copy[idx] = { ...copy[idx], amount: Number(e.target.value) };
                          setLineItems(copy);
                        }}
                        className="w-full rounded border border-slate-200 px-1.5 py-1"
                      />
                    </td>
                    <td className="p-1.5 text-center">
                      <button
                        type="button"
                        onClick={() => setLineItems((prev) => prev.filter((_, i) => i !== idx))}
                        className="text-slate-400 hover:text-rose-600"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        {ext.corrections.length > 0 && (
          <div className="pt-2 border-t border-slate-100">
            <div className="text-xs font-semibold text-slate-600 mb-1">
              Logged Human Corrections ({ext.corrections.length})
            </div>
            <div className="space-y-1 max-h-24 overflow-y-auto text-xs text-slate-500">
              {ext.corrections.map((c) => (
                <div key={c.id}>
                  <span className="font-mono text-slate-700">{c.field_name}:</span>{" "}
                  {c.original_value ?? "empty"} &rarr;{" "}
                  <span className="font-medium text-emerald-700">{c.corrected_value}</span>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2 pt-4 border-t border-slate-200">
        <button
          type="button"
          disabled={saveMutation.isPending}
          onClick={() => saveMutation.mutate()}
          className="rounded-lg border border-slate-300 px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50"
        >
          Save edits
        </button>
        <div className="flex items-center gap-2">
          <button
            type="button"
            disabled={rejectMutation.isPending}
            onClick={() => rejectMutation.mutate()}
            className="inline-flex items-center gap-1.5 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs font-medium text-rose-700 hover:bg-rose-100"
          >
            <XCircle className="h-4 w-4" />
            Reject
          </button>
          <button
            type="button"
            disabled={approveMutation.isPending}
            onClick={() => approveMutation.mutate()}
            className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-4 py-2 text-xs font-medium text-white hover:bg-emerald-700"
          >
            <CheckCircle2 className="h-4 w-4" />
            Approve
          </button>
        </div>
      </div>
    </>
  );
}

function DocumentReviewContent() {
  const params = useParams<{ id: string }>();
  const searchParams = useSearchParams();
  const docId = params.id;
  const initialPage = Number(searchParams.get("page") || "1");
  const queryClient = useQueryClient();

  const [activeField, setActiveField] = useState<string | null>("vendor");
  const [feedback, setFeedback] = useState<string | null>(null);

  const docQuery = useQuery({
    queryKey: ["document", docId],
    queryFn: () => apiFetch<DocumentItem>(`/documents/${docId}`),
    refetchInterval: (q) =>
      q.state.data && ["uploaded", "processing"].includes(q.state.data.status) ? 2000 : false,
  });

  const fileUrlQuery = useQuery({
    queryKey: ["document-file", docId],
    queryFn: () => apiFetch<FileUrlPayload>(`/documents/${docId}/file-url`),
  });

  const extQuery = useQuery({
    queryKey: ["extraction", docId],
    queryFn: () => apiFetch<Extraction>(`/documents/${docId}/extraction`),
    enabled: Boolean(
      docQuery.data && !["uploaded", "processing"].includes(docQuery.data.status),
    ),
    retry: false,
  });

  const reprocessMutation = useMutation({
    mutationFn: () => apiFetch(`/documents/${docId}/reprocess`, { method: "POST" }),
    onSuccess: () => {
      setFeedback("Reprocessing queued...");
      void queryClient.invalidateQueries({ queryKey: ["document", docId] });
    },
  });

  const handleExport = async (format: "json" | "csv") => {
    const { access } = getStoredTokens();
    const res = await fetch(`${getApiBaseUrl()}/documents/${docId}/export?format=${format}`, {
      headers: access ? { Authorization: `Bearer ${access}` } : {},
    });
    if (!res.ok) return;
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${docId}.${format}`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const doc = docQuery.data;
  const ext = extQuery.data;
  const fileInfo = fileUrlQuery.data;

  return (
    <AppShell>
      <div className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <Link
              href="/documents"
              className="p-2 rounded-lg border border-slate-200 bg-white text-slate-600 hover:bg-slate-50"
            >
              <ArrowLeft className="h-4 w-4" />
            </Link>
            <div>
              <h1 className="text-lg font-semibold text-slate-900">
                {doc?.filename || "Document Review"}
              </h1>
              <div className="flex items-center gap-2 text-xs text-slate-500">
                <span className="capitalize">Status: {doc?.status.replace("_", " ")}</span>
                {ext && (
                  <>
                    <span>·</span>
                    <span>Model: {ext.model}</span>
                    <span>·</span>
                    <span>Repairs: {ext.repair_attempts}</span>
                    <span>·</span>
                    <span>Cost: ${ext.cost_usd.toFixed(4)}</span>
                  </>
                )}
              </div>
            </div>
          </div>

          <div className="flex items-center gap-2 text-xs">
            <span className="hidden md:inline-flex items-center gap-1 px-2.5 py-1 rounded bg-slate-100 text-slate-600">
              <Keyboard className="h-3.5 w-3.5" />
              Ctrl+Enter Approve · Alt+N Next Uncertain Field
            </span>
            <button
              type="button"
              onClick={() => void handleExport("json")}
              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-slate-200 bg-white hover:bg-slate-50"
            >
              <Download className="h-3.5 w-3.5" />
              JSON
            </button>
            <button
              type="button"
              onClick={() => reprocessMutation.mutate()}
              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-slate-200 bg-white hover:bg-slate-50"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Reprocess
            </button>
          </div>
        </div>

        {feedback && (
          <div className="rounded-lg bg-emerald-50 border border-emerald-200 px-4 py-2 text-sm text-emerald-800">
            {feedback}
          </div>
        )}

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 min-h-[700px]">
          <div className="h-[720px]">
            {fileInfo ? (
              <PdfHighlightViewer
                fileUrl={fileInfo.url}
                pageImageUrls={fileInfo.page_image_urls}
                mimeType={fileInfo.mime_type}
                pageCount={fileInfo.page_count}
                fieldBboxes={ext?.field_bboxes || {}}
                activeField={activeField}
                initialPage={initialPage}
              />
            ) : (
              <div className="h-full border border-slate-200 rounded-xl bg-white flex items-center justify-center text-sm text-slate-400">
                Loading document preview...
              </div>
            )}
          </div>

          <div className="bg-white border border-slate-200 rounded-xl p-5 flex flex-col justify-between space-y-5 overflow-y-auto max-h-[720px]">
            {!ext ? (
              <div className="py-16 text-center text-sm text-slate-500">
                {doc?.status === "failed"
                  ? `Processing failed: ${doc.error || "Unknown error"}`
                  : "Document is currently processing in the LangGraph pipeline..."}
              </div>
            ) : (
              <ExtractionEditor
                key={`${ext.id}:${ext.version}`}
                ext={ext}
                docId={docId}
                onActiveFieldChange={setActiveField}
                onFeedback={setFeedback}
              />
            )}
          </div>
        </div>
      </div>
    </AppShell>
  );
}

export default function DocumentReviewPage() {
  return (
    <Suspense
      fallback={
        <div className="min-h-screen flex items-center justify-center text-sm text-slate-500">
          Loading document review...
        </div>
      }
    >
      <DocumentReviewContent />
    </Suspense>
  );
}
