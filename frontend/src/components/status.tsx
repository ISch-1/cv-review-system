import { CheckCircle2, CircleAlert, CircleDashed, Clock, Loader2, RotateCcw, ScanText, XCircle } from "lucide-react";
import type { ReportStatus, TemplateStatus } from "@/lib/types";
import { Badge, type Tone } from "./ui/primitives";

/*
 * The words used for status everywhere (one glossary):
 * reports  Waiting · Being prepared · Ready · Failed · Needs attention
 * templates Being read · Awaiting review · Could not be read · Not in use · In use · Cancelled
 * Status is always icon + words, never colour alone.
 */
const REPORT: Record<ReportStatus, { label: string; tone: Tone; icon: React.ComponentType<{ className?: string }> }> = {
  queued: { label: "Waiting", tone: "neutral", icon: Clock },
  processing: { label: "Being prepared", tone: "info", icon: Loader2 },
  ready: { label: "Ready", tone: "success", icon: CheckCircle2 },
  failed: { label: "Failed", tone: "danger", icon: XCircle },
  needs_attention: { label: "Needs attention", tone: "warning", icon: CircleAlert },
};

export function ReportStatusBadge({ status, retrying }: { status: ReportStatus; retrying?: boolean }) {
  if (retrying) {
    return (
      <Badge tone="warning">
        <RotateCcw /> Waiting to retry
      </Badge>
    );
  }
  const { label, tone, icon: Icon } = REPORT[status];
  return (
    <Badge tone={tone}>
      <Icon className={status === "processing" ? "animate-spin" : undefined} />
      {label}
    </Badge>
  );
}

const TEMPLATE: Record<TemplateStatus, { label: string; tone: Tone; icon: React.ComponentType<{ className?: string }> }> = {
  analyzing: { label: "Being read", tone: "info", icon: ScanText },
  review: { label: "Awaiting review", tone: "warning", icon: CircleAlert },
  failed: { label: "Could not be read", tone: "danger", icon: XCircle },
  confirmed: { label: "Not in use", tone: "neutral", icon: CircleDashed },
  cancelled: { label: "Cancelled", tone: "neutral", icon: XCircle },
};

export function TemplateStatusBadge({ status, active }: { status: TemplateStatus; active?: boolean }) {
  if (active) {
    return (
      <Badge tone="primary">
        <CheckCircle2 /> In use
      </Badge>
    );
  }
  const { label, tone, icon: Icon } = TEMPLATE[status];
  return (
    <Badge tone={tone}>
      <Icon className={status === "analyzing" ? "animate-pulse-soft" : undefined} />
      {label}
    </Badge>
  );
}
