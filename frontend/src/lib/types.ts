// Mirrors backend/app/api/schemas.py

export type Role = "reviewer" | "manager";

export interface User {
  id: number;
  email: string;
  name: string;
  role: Role;
}

export type ReportStatus = "queued" | "processing" | "ready" | "failed" | "needs_attention";

export interface Report {
  id: number;
  status: ReportStatus;
  message: string | null;
  warnings: string[];
  template_version_id: number;
  template_version_number: number | null;
  template_is_active: boolean;
  cv_version: number;
  created_at: string;
  finished_at: string | null;
  queue_ahead: number | null;
  eta_seconds: number | null;
  downloaded_at: string | null;
  /** Only for a document that gave no report: a message asking its author for the CV. */
  reply: ReplyDraft | null;
  other_position: boolean;
}

export interface ReplyDraft {
  to: string | null;
  subject: string;
  body: string;
}

export interface QueueItem {
  kind: "generate_report" | "interpret_template" | "template_trial";
  id: number;
  label: string;
  context: string;
  link: string;
  state: "processing" | "waiting" | "retrying";
  message: string | null;
  place: number;
  eta_seconds: number | null;
  queued_at: string | null;
  /** Whether this user may take it out of the queue. */
  removable: boolean;
}

/** A report prepared with a template under review, from a real candidate's CV. */
export interface TemplateTrial {
  id: number;
  status: ReportStatus;
  candidate_id: number;
  candidate_name: string;
  position_title: string;
  message: string | null;
  warnings: string[];
  created_at: string;
  finished_at: string | null;
  eta_seconds: number | null;
}

export interface TrialCandidate {
  id: number;
  name: string;
  position_title: string;
  hiring_company: string;
}

export interface Queue {
  total: number;
  seconds_per_item: number;
  items: QueueItem[];
}

export interface Candidate {
  id: number;
  name: string;
  created_at: string;
  cv_filename: string | null;
  cv_version: number;
  cv_uploaded_at: string | null;
  report: Report | null;
  outdated: boolean;
  possible_duplicate: boolean;
  report_count: number;
}

export interface PositionSummary {
  id: number;
  job_title: string;
  hiring_company: string;
  created_at: string;
  created_by: string;
  candidates: number;
  ready: number;
  in_progress: number;
  needs_attention: number;
  outdated: number;
  mixed_versions: boolean;
  updated_at: string;
}

export interface PositionDetail extends PositionSummary {
  candidate_list: Candidate[];
  /** Candidates who are probably one person, one group per person. */
  duplicates: { candidate_ids: number[]; reasons: string[] }[];
}

export interface UploadResult {
  filename: string;
  candidate_id: number | null;
  error: string | null;
  /** The same file was already uploaded to this position (the name it was added under). */
  duplicate_of: string | null;
}

export type TemplateStatus = "analyzing" | "review" | "failed" | "confirmed" | "cancelled";

export interface Template {
  id: number;
  number: number | null;
  status: TemplateStatus;
  filename: string;
  is_active: boolean;
  uploaded_at: string;
  uploaded_by: string | null;
  confirmed_at: string | null;
  activated_at: string | null;
  error: string | null;
}

export type MissingPolicy = "remove_line" | "keep_label";

export interface FieldReview {
  path: string;
  label: string;
  description: string;
  kind: "text" | "list";
  source: string;
  missing: MissingPolicy;
  /** Contact details always stay in the report, so their rule cannot be changed. */
  appears_in: string[];
  fields: FieldReview[];
}

export interface TemplateDetail extends Template {
  fields: FieldReview[];
  removed_text: string[];
  notes: string[];
  warnings: string[];
  changes: { compared_with: number | null; added: string[]; removed: string[] } | null;
}

/** A candidate found by the search box, in any position the user can see. */
export interface CandidateHit {
  id: number;
  name: string;
  position_id: number;
  position_title: string;
  hiring_company: string;
  status: ReportStatus | null;
}

export interface CvFile {
  id: number;
  version: number;
  filename: string;
  uploaded_at: string;
  kind: "pdf" | "docx";
}

export interface CandidateDetail {
  id: number;
  name: string;
  position_id: number;
  position_title: string;
  hiring_company: string;
  cv_files: CvFile[];
  reports: Report[]; // newest first
}
