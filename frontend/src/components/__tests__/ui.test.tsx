import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import React from "react";

vi.mock("react-pdf", () => ({
  pdfjs: { GlobalWorkerOptions: { workerSrc: "" } },
  Document: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
  Page: ({ pageNumber }: { pageNumber: number }) => <div>PDF Page {pageNumber}</div>,
}));

import { PdfHighlightViewer } from "@/components/PdfHighlightViewer";
import { formatCurrency } from "@/lib/utils";

describe("DocFlow frontend helpers & viewer", () => {
  it("formats currency cleanly", () => {
    expect(formatCurrency(125.5, "USD")).toBe("$125.50");
  });

  it("renders page preview image with bounding box overlay", () => {
    render(
      <PdfHighlightViewer
        fileUrl="https://example.com/page1.png"
        pageImageUrls={["https://example.com/page1.png"]}
        mimeType="image/png"
        pageCount={1}
        fieldBboxes={{
          vendor: { page: 1, bbox: [0.1, 0.1, 0.5, 0.15] },
        }}
        activeField="vendor"
      />,
    );
    expect(screen.getByText("Page 1 of 1")).toBeInTheDocument();
    expect(screen.getByTitle("vendor")).toBeInTheDocument();
  });
});
