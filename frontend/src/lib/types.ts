export interface User {
  id: string;
  email: string;
  full_name: string | null;
  created_at: string;
}

export interface TokenResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
  tenant_id: string;
  role: string;
  user: User;
}

export interface MeResponse {
  user: User | null;
  tenant_id: string;
  tenant_name: string;
  role: string;
  auth_type: string;
  memberships: Array<{
    tenant_id: string;
    tenant_name: string;
    role: string;
  }>;
}

export interface DocumentItem {
  id: string;
  tenant_id: string;
  filename: string;
  storage_key: string;
  sha256: string | null;
  mime_type: string;
  file_size_bytes: number;
  page_count: number;
  status: "uploaded" | "processing" | "needs_review" | "approved" | "rejected" | "failed";
  doc_type: string;
  error: string | null;
  created_at: string;
  updated_at: string;
}

export interface LineItem {
  id?: string;
  line_index?: number;
  description: string;
  quantity: number;
  unit_price: number;
  amount: number;
}

export interface FieldBbox {
  page: number;
  bbox: [number, number, number, number];
}

export interface FieldCorrection {
  id: string;
  field_name: string;
  original_value: string | null;
  corrected_value: string | null;
  created_at: string;
}

export interface Extraction {
  id: string;
  tenant_id: string;
  document_id: string;
  version: number;
  status: string;
  fields: {
    vendor: string;
    invoice_number: string;
    date: string;
    currency: string;
    subtotal: number;
    tax: number;
    total: number;
    line_items: LineItem[];
  };
  confidences: Record<string, number>;
  field_bboxes: Record<string, FieldBbox>;
  validation_errors: string[];
  model: string;
  prompt_version: string;
  tokens_in: number;
  tokens_out: number;
  cost_usd: number;
  latency_ms: number;
  repair_attempts: number;
  line_items: LineItem[];
  corrections: FieldCorrection[];
}

export interface SearchHit {
  chunk_id: string;
  document_id: string;
  filename: string;
  page: number;
  text: string;
  bbox: { page?: number; rect?: number[] };
  score: number;
  vec_rank: number | null;
  fts_rank: number | null;
}

export interface Citation {
  document_id: string;
  filename: string;
  page: number;
  bbox: Record<string, unknown>;
  quote: string;
}

export interface VendorSpendItem {
  vendor: string;
  currency: string;
  invoice_count: number;
  total_spend: number;
  spend_share_pct: number;
  spend_rank: number;
}

export interface MonthlySpendItem {
  month: string;
  currency: string;
  invoice_count: number;
  monthly_spend: number;
  cumulative_spend: number;
  mom_delta: number | null;
}

export interface AccuracySummary {
  total_documents: number;
  approved_documents: number;
  needs_review_documents: number;
  total_corrections: number;
  overall_field_accuracy_pct: number;
  avg_latency_ms: number;
  total_cost_usd: number;
  series: Array<{
    bucket_date: string;
    extractions_count: number;
    corrections_count: number;
    estimated_field_accuracy_pct: number;
    rolling_avg_accuracy_pct: number;
  }>;
}

export interface WebhookEndpoint {
  id: string;
  url: string;
  events: string[];
  active: boolean;
  created_at: string;
  secret?: string | null;
}

export interface WebhookDelivery {
  id: string;
  endpoint_id: string;
  event_id: string;
  event_type: string;
  status: string;
  attempts: number;
  response_code: number | null;
  last_error: string | null;
  created_at: string;
}

export interface ApiKeyItem {
  id: string;
  name: string;
  prefix: string;
  role: string;
  last_used_at: string | null;
  revoked_at: string | null;
  created_at: string;
  raw_key?: string;
}
