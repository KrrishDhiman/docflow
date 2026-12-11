"use client";

import React, { useRef, useState } from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  Download,
  FileUp,
  RefreshCw,
  Search,
  Trash2,
} from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { ApiError, apiFetch, getApiBaseUrl, getStoredTokens } from "@/lib/api";
import type { DocumentItem } from "@/lib/types";
import { cn } from "@/lib/utils";

const STATUS_BADGES: Record<string, string> = {
  uploaded: "bg-slate-100 text-slate-700",
  processing: "bg-blue-100 text-blue-700",
  needs_review: "bg-amber-100 text-amber-800",
  approved: "bg-emerald-100 text-emerald-800",
  rejected: "bg-rose-100 text-rose-800",
  failed: "bg-red-100 text-red-800",
};

export default function DocumentsPage() {
  const queryClient = useQueryClient();
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [statusFilter, setStatusFilter] = useState<string>("");
  const [searchQuery, setSearchQuery] = useState<string>("");
  const [uploadAlert, setUploadAlert] = useState<{
    type: "error" | "duplicate" | "success";
    text: string;
    duplicateId?: string;
  } | null>(null);
  const [uploading, setUploading] = useState(false);

  const docsQuery = useQuery({
    queryKey: ["documents", statusFilter, searchQuery],
    queryFn: async () => {
      const params = new URLSearchParams();
      if (statusFilter) params.set("status", statusFilter);
      if (searchQuery.trim()) params.set("q", searchQuery.trim());
      return apiFetch<{ items: DocumentItem[]; total: number }>(
        `/documents?${params.toString()}`,
      );
    },
    refetchInterval: (query) => {
      const items = query.state.data?.items || [];
      return items.some((d) => d.status === "uploaded" || d.status === "processing") ? 2000 : false;
    },
  });

  const reprocessMutation = useMutation({
    mutationFn: (id: string) => apiFetch(`/documents/${id}/reprocess`, { method: "POST" }),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["documents"] }),
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) => apiFetch(`/documents/${id}`, { method: "DELETE" }),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["documents"] }),
  });

  const handleFileUpload = async (files: FileList | null) => {
    if (!files || files.length === 0) return;
    setUploadAlert(null);
    setUploading(true);

    try {
      for (const file of Array.from(files)) {
        const mimeType =
          file.type ||
          (file.name.toLowerCase().endsWith(".pdf") ? "application/pdf" : "image/png");

        const init = await apiFetch<{
          document_id: string;
          upload_url: string;
          storage_key: string;
        }>("/documents/upload-url", {
          method: "POST",
          body: JSON.stringify({
            filename: file.name,
            mime_type: mimeType,
            file_size_bytes: file.size,
          }),
        });

        const putRes = await fetch(init.upload_url, {
          method: "PUT",
          headers: { "Content-Type": mimeType },
          body: file,
        });
        if (!putRes.ok) {
          throw new Error(`Direct object storage upload failed (${putRes.status})`);
        }

        await apiFetch(`/documents/${init.document_id}/complete`, { method: "POST" });
        setUploadAlert({
          type: "success",
          text: `Uploaded ${file.name}. Pipeline extraction queued.`,
        });
      }
      await queryClient.invalidateQueries({ queryKey: ["documents"] });
    } catch (err) {
      if (err instanceof ApiError && err.status === 409 && typeof err.detail === "object" && err.detail) {
        const d = err.detail as { message?: string; duplicate_of?: string; filename?: string };
        setUploadAlert({
          type: "duplicate",
          text: `Duplicate file detected (matches ${d.filename || "existing document"}).`,
          duplicateId: d.duplicate_of,
        });
      } else {
        setUploadAlert({
          type: "error",
          text: err instanceof Error ? err.message : "Upload failed",
        });
      }
    } finally {
      setUploading(false);
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  };

  const handleExport = async (format: "csv" | "json") => {
    const { access } = getStoredTokens();
    const res = await fetch(`${getApiBaseUrl()}/exports/extractions?format=${format}&status=`, {
      headers: access ? { Authorization: `Bearer ${access}` } : {},
    });
    if (!res.ok) return;
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `docflow-extractions.${format}`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const items = docsQuery.data?.items || [];

  return (
    <AppShell>
      <div className="space-y-6">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div>
            <h1 className="text-2xl font-semibold text-slate-900">Documents</h1>
            <p className="text-sm text-slate-500">
              Upload invoices &amp; receipts directly to object storage for structured extraction.
            </p>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => void handleExport("csv")}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              <Download className="h-3.5 w-3.5" />
              Export CSV
            </button>
            <button
              type="button"
              onClick={() => void handleExport("json")}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              <Download className="h-3.5 w-3.5" />
              Export JSON
            </button>
          </div>
        </div>

        {/* Upload Dropzone */}
        <div
          onDragOver={(e) => e.preventDefault()}
          onDrop={(e) => {
            e.preventDefault();
            void handleFileUpload(e.dataTransfer.files);
          }}
          className="rounded-xl border-2 border-dashed border-slate-300 bg-white p-6 text-center hover:border-indigo-400 transition-colors"
        >
          <input
            ref={fileInputRef}
            type="file"
            accept=".pdf,image/png,image/jpeg,image/webp"
            multiple
            className="hidden"
            onChange={(e) => void handleFileUpload(e.target.files)}
            data-testid="file-upload-input"
          />
          <FileUp className="h-8 w-8 mx-auto text-indigo-500 mb-2" />
          <p className="text-sm font-medium text-slate-800">
            {uploading ? "Uploading directly to object storage..." : "Drop PDF or scanned invoice image here"}
          </p>
          <p className="text-xs text-slate-500 mt-1">
            Supports PDF, PNG, JPEG, WEBP up to 20 MB · SHA-256 deduplicated
          </p>
          <button
            type="button"
            disabled={uploading}
            onClick={() => fileInputRef.current?.click()}
            className="mt-3 inline-flex items-center rounded-lg bg-indigo-600 px-4 py-2 text-xs font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
          >
            Choose file
          </button>
        </div>

        {uploadAlert && (
          <div
            className={cn(
              "rounded-lg border px-4 py-3 text-sm flex items-center justify-between",
              uploadAlert.type === "success" && "bg-emerald-50 border-emerald-200 text-emerald-800",
              uploadAlert.type === "duplicate" && "bg-amber-50 border-amber-200 text-amber-800",
              uploadAlert.type === "error" && "bg-red-50 border-red-200 text-red-800",
            )}
          >
            <div className="flex items-center gap-2">
              <AlertTriangle className="h-4 w-4 shrink-0" />
              <span>{uploadAlert.text}</span>
            </div>
            {uploadAlert.duplicateId && (
              <Link
                href={`/documents/${uploadAlert.duplicateId}`}
                className="text-xs font-semibold underline ml-4"
              >
                Open existing document
              </Link>
            )}
          </div>
        )}

        {/* Filters */}
        <div className="flex flex-col sm:flex-row gap-3 items-stretch sm:items-center justify-between">
          <div className="flex flex-wrap gap-1.5">
            {["", "needs_review", "approved", "processing", "rejected", "failed"].map((st) => (
              <button
                key={st || "all"}
                type="button"
                onClick={() => setStatusFilter(st)}
                className={cn(
                  "px-3 py-1.5 rounded-lg text-xs font-medium border",
                  statusFilter === st
                    ? "bg-indigo-600 text-white border-indigo-600"
                    : "bg-white text-slate-600 border-slate-200 hover:bg-slate-50",
                )}
              >
                {st ? st.replace("_", " ") : "All"}
              </button>
            ))}
          </div>

          <div className="relative w-full sm:w-64">
            <Search className="h-4 w-4 text-slate-400 absolute left-3 top-2.5" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Filter by filename..."
              className="w-full rounded-lg border border-slate-200 bg-white pl-9 pr-3 py-1.5 text-sm"
            />
          </div>
        </div>

        {/* Document Table */}
        <div className="bg-white border border-slate-200 rounded-xl overflow-hidden shadow-xs">
          <table className="w-full text-sm text-left">
            <thead className="bg-slate-50 border-b border-slate-200 text-xs uppercase text-slate-500">
              <tr>
                <th className="px-4 py-3">Document</th>
                <th className="px-4 py-3">Type</th>
                <th className="px-4 py-3">Pages</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3">Uploaded</th>
                <th className="px-4 py-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {docsQuery.isLoading ? (
                <tr>
                  <td colSpan={6} className="px-4 py-8 text-center text-slate-400">
                    Loading documents...
                  </td>
                </tr>
              ) : items.length === 0 ? (
                <tr>
                  <td colSpan={6} className="px-4 py-8 text-center text-slate-400">
                    No documents yet. Upload an invoice PDF or image above to get started.
                  </td>
                </tr>
              ) : (
                items.map((doc) => (
                  <tr key={doc.id} className="hover:bg-slate-50/70">
                    <td className="px-4 py-3 font-medium">
                      <Link
                        href={`/documents/${doc.id}`}
                        className="text-indigo-600 hover:underline"
                      >
                        {doc.filename}
                      </Link>
                    </td>
                    <td className="px-4 py-3 text-slate-600 capitalize">{doc.doc_type}</td>
                    <td className="px-4 py-3 text-slate-600">{doc.page_count || "—"}</td>
                    <td className="px-4 py-3">
                      <span
                        className={cn(
                          "inline-flex px-2.5 py-0.5 rounded-full text-xs font-medium capitalize",
                          STATUS_BADGES[doc.status] || "bg-slate-100 text-slate-700",
                        )}
                      >
                        {doc.status.replace("_", " ")}
                      </span>
                    </td>
                    <td className="px-4 py-3 text-slate-500 text-xs">
                      {new Date(doc.created_at).toLocaleString()}
                    </td>
                    <td className="px-4 py-3 text-right space-x-2">
                      <button
                        type="button"
                        onClick={() => reprocessMutation.mutate(doc.id)}
                        title="Reprocess"
                        className="p-1.5 rounded border border-slate-200 text-slate-600 hover:bg-slate-100"
                      >
                        <RefreshCw className="h-3.5 w-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={() => deleteMutation.mutate(doc.id)}
                        title="Delete"
                        className="p-1.5 rounded border border-slate-200 text-rose-600 hover:bg-rose-50"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </AppShell>
  );
}
