"use client";

import React, { useState } from "react";
import { Document as PdfDocument, Page as PdfPage, pdfjs } from "react-pdf";
import { ChevronLeft, ChevronRight, ZoomIn, ZoomOut } from "lucide-react";
import type { FieldBbox } from "@/lib/types";

pdfjs.GlobalWorkerOptions.workerSrc = "/pdf.worker.min.mjs";

interface PdfHighlightViewerProps {
  fileUrl: string;
  pageImageUrls: string[];
  mimeType: string;
  pageCount: number;
  fieldBboxes: Record<string, FieldBbox>;
  activeField: string | null;
  initialPage?: number;
}

export function PdfHighlightViewer({
  fileUrl,
  pageImageUrls,
  mimeType,
  pageCount,
  fieldBboxes,
  activeField,
  initialPage = 1,
}: PdfHighlightViewerProps) {
  const [pageNumber, setPageNumber] = useState(initialPage);
  const [numPages, setNumPages] = useState(Math.max(1, pageCount));
  const [scale, setScale] = useState(1.0);
  const [pdfFailed, setPdfFailed] = useState(false);

  const activeBox = activeField ? fieldBboxes[activeField] : undefined;
  const displayPage = activeBox?.page || pageNumber;

  const boxesOnPage = Object.entries(fieldBboxes).filter(([, box]) => box.page === displayPage);
  const isPdf = mimeType === "application/pdf" && !pdfFailed;
  const fallbackImg = pageImageUrls[displayPage - 1] || fileUrl;

  return (
    <div className="flex flex-col h-full border border-slate-200 rounded-xl bg-white overflow-hidden">
      <div className="flex items-center justify-between px-3 py-2 border-b border-slate-200 bg-slate-50 text-xs">
        <div className="flex items-center gap-2">
          <button
            type="button"
            disabled={displayPage <= 1}
            onClick={() => setPageNumber(Math.max(1, displayPage - 1))}
            className="p-1 rounded border border-slate-200 bg-white disabled:opacity-40"
            aria-label="Previous page"
          >
            <ChevronLeft className="h-3.5 w-3.5" />
          </button>
          <span className="font-medium text-slate-700">
            Page {displayPage} of {numPages}
          </span>
          <button
            type="button"
            disabled={displayPage >= numPages}
            onClick={() => setPageNumber(Math.min(numPages, displayPage + 1))}
            className="p-1 rounded border border-slate-200 bg-white disabled:opacity-40"
            aria-label="Next page"
          >
            <ChevronRight className="h-3.5 w-3.5" />
          </button>
        </div>

        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => setScale((s) => Math.max(0.6, Number((s - 0.15).toFixed(2))))}
            className="p-1 rounded border border-slate-200 bg-white"
            aria-label="Zoom out"
          >
            <ZoomOut className="h-3.5 w-3.5" />
          </button>
          <span className="w-11 text-center font-mono text-slate-600">
            {Math.round(scale * 100)}%
          </span>
          <button
            type="button"
            onClick={() => setScale((s) => Math.min(2.0, Number((s + 0.15).toFixed(2))))}
            className="p-1 rounded border border-slate-200 bg-white"
            aria-label="Zoom in"
          >
            <ZoomIn className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>

      <div className="flex-1 overflow-auto p-4 bg-slate-100 flex justify-center items-start">
        <div className="relative inline-block shadow-md bg-white">
          {isPdf ? (
            <PdfDocument
              file={fileUrl}
              onLoadSuccess={({ numPages: n }) => setNumPages(n)}
              onLoadError={() => setPdfFailed(true)}
              loading={<div className="p-12 text-xs text-slate-400">Rendering PDF...</div>}
            >
              <PdfPage
                pageNumber={displayPage}
                width={Math.round(520 * scale)}
                renderTextLayer={false}
                renderAnnotationLayer={false}
              />
            </PdfDocument>
          ) : (
            // eslint-disable-next-line @next/next/no-img-element
            <img
              src={fallbackImg}
              alt={`Document page ${displayPage}`}
              style={{ width: `${Math.round(520 * scale)}px` }}
              className="block h-auto"
            />
          )}

          {/* Bounding box highlights */}
          <div className="pointer-events-none absolute inset-0">
            {boxesOnPage.map(([field, box]) => {
              const [x0, y0, x1, y1] = box.bbox;
              const isSelected = field === activeField;
              return (
                <div
                  key={field}
                  title={field}
                  style={{
                    left: `${x0 * 100}%`,
                    top: `${y0 * 100}%`,
                    width: `${Math.max(1, (x1 - x0) * 100)}%`,
                    height: `${Math.max(1, (y1 - y0) * 100)}%`,
                  }}
                  className={
                    isSelected
                      ? "absolute rounded border-2 border-indigo-600 bg-indigo-500/20 ring-2 ring-indigo-300 transition-all"
                      : "absolute rounded border border-emerald-500/60 bg-emerald-400/10"
                  }
                />
              );
            })}
          </div>
        </div>
      </div>
    </div>
  );
}
