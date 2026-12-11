import { expect, test } from "@playwright/test";
import path from "path";

test("demo workspace upload, review, approve, ask, and analytics flow", async ({ page }) => {
  await page.goto("/login");
  await page.getByRole("button", { name: /Launch Demo Workspace/i }).click();
  await expect(page).toHaveURL(/\/documents/);

  const samplePdfPath = path.resolve(
    process.cwd(),
    "..",
    "evals",
    "data",
    "train_80",
    "inv-2001.pdf",
  );
  const input = page.getByTestId("file-upload-input");
  await input.setInputFiles(samplePdfPath);

  const docLink = page.getByRole("link", { name: "inv-2001.pdf" });
  await expect(docLink).toBeVisible({ timeout: 20_000 });
  await docLink.click();
  await expect(page).toHaveURL(/\/documents\/.+/);

  // Wait for extraction form to appear after Celery worker completes
  await expect(page.getByRole("button", { name: /Approve/i })).toBeVisible({ timeout: 30_000 });
  await page.getByRole("button", { name: /Approve/i }).click();
  await expect(page.getByText(/Document approved/i)).toBeVisible();

  await page.getByRole("link", { name: "Search & Ask" }).click();
  await expect(page).toHaveURL(/\/ask/);
  await page.getByPlaceholder(/How much did we pay/i).fill("How many invoices do we have in total?");
  await page.getByRole("button", { name: "Ask" }).click();
  await expect(page.getByText(/Tool used: sql/i)).toBeVisible({ timeout: 15_000 });

  await page.getByRole("link", { name: "Analytics" }).click();
  await expect(page).toHaveURL(/\/analytics/);
  await expect(page.getByText("Approved Spend")).toBeVisible();
});
