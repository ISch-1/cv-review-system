"use client";

import { Download, FileCheck2, Loader2 } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { DocxPreview } from "@/components/docx-preview";
import { Callout } from "@/components/ui/blocks";
import { Button } from "@/components/ui/button";
import { api, errorMessage, fileUrl } from "@/lib/api-client";
import { useAction, useTemplateTrial, useTrialCandidates } from "@/lib/queries";
import type { TemplateTrial } from "@/lib/types";
import { formatEta } from "@/lib/utils";

/**
 * Try a template on a real CV before it is used: the manager picks a candidate whose CV already
 * gave a report, and sees the report this template would write for them. It is a trial, not the
 * candidate's report, and the next trial replaces it.
 */
export function TemplateTrialPanel({ templateId, height }: { templateId: number; height: string }) {
  const trial = useTemplateTrial(templateId, true);
  const options = useTrialCandidates(templateId, true);
  const [candidateId, setCandidateId] = useState<string>("");
  const start = useAction((id: number) => api.post<TemplateTrial>(`/templates/${templateId}/trial`, { candidate_id: id }));

  const current = trial.data ?? null;
  const busy = current?.status === "queued" || current?.status === "processing";

  // Start from the candidate of the last trial, or the first one offered.
  useEffect(() => {
    if (candidateId) return;
    const first = current?.candidate_id ?? options.data?.[0]?.id;
    if (first) setCandidateId(String(first));
  }, [candidateId, current?.candidate_id, options.data]);

  async function onStart() {
    if (!candidateId) return;
    try {
      await start.mutateAsync(Number(candidateId));
    } catch (e) {
      toast.error(errorMessage(e));
    }
  }

  if (options.data && options.data.length === 0) {
    return (
      <Callout tone="info" title="No CV to try it with yet">
        A trial uses a CV that already gave a report. Once a reviewer has a report ready, you can see this template filled with
        their real data here.
      </Callout>
    );
  }

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-end gap-2">
        <label className="min-w-0 flex-1 space-y-1">
          <span className="block text-caption font-semibold text-muted-foreground">CV to try it with</span>
          <select
            value={candidateId}
            onChange={(e) => setCandidateId(e.target.value)}
            disabled={!options.data || busy}
            className="h-9 w-full rounded-md border border-input bg-background px-2 text-small outline-none focus-visible:border-ring disabled:opacity-60"
          >
            {options.data?.map((o) => (
              <option key={o.id} value={o.id}>
                {o.name} · {o.position_title}, {o.hiring_company}
              </option>
            ))}
          </select>
        </label>
        <Button onClick={onStart} disabled={!candidateId || busy || start.isPending}>
          {busy || start.isPending ? <Loader2 className="animate-spin" /> : <FileCheck2 />}
          {current && String(current.candidate_id) === candidateId ? "Try again" : "Prepare a trial report"}
        </Button>
      </div>

      {!current && (
        <p className="text-small text-muted-foreground">
          The AI reads the CV and fills this template, as it would for a real report. It takes about a minute and does not change the
          candidate&apos;s report.
        </p>
      )}

      {current && busy && (
        <Callout tone="info" title={`Preparing a trial report for ${current.candidate_name}`}>
          {current.status === "processing"
            ? "The AI is reading the CV."
            : current.eta_seconds != null
              ? `Waiting in the queue; it should be ready in ${formatEta(current.eta_seconds)}.`
              : "Waiting in the queue."}
          {current.message && <> {current.message}</>}
        </Callout>
      )}

      {current && (current.status === "failed" || current.status === "needs_attention") && (
        <Callout tone="danger" title={`The trial for ${current.candidate_name} did not work`}>
          {current.message}
        </Callout>
      )}

      {current?.status === "ready" && (
        <>
          <div className="flex items-baseline justify-between gap-3 text-caption text-muted-foreground">
            <span className="truncate">
              Trial for{" "}
              <Link href={`/candidates/${current.candidate_id}`} className="font-semibold text-foreground underline-offset-2 hover:underline">
                {current.candidate_name}
              </Link>{" "}
              · {current.position_title}
            </span>
            <a href={fileUrl(`/template-trials/${current.id}/download`)} download className="inline-flex shrink-0 items-center gap-1 font-semibold text-primary hover:underline">
              <Download className="size-3.5" aria-hidden /> Download
            </a>
          </div>
          {current.warnings.length > 0 && (
            <Callout tone="warning" title="Points to check">
              <ul className="list-disc space-y-0.5 pl-4">
                {current.warnings.map((w) => (
                  <li key={w}>{w}</li>
                ))}
              </ul>
            </Callout>
          )}
          <DocxPreview
            key={current.id}
            url={fileUrl(`/template-trials/${current.id}/download`)}
            height={height}
            label={`Trial report for ${current.candidate_name}`}
          />
        </>
      )}
    </div>
  );
}
