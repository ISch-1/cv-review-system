"use client";

import { ChevronRight, CircleAlert, Download, FileUp, MoreHorizontal, Pencil, RefreshCw, Trash2, Undo2, Users, X } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useRef, useState } from "react";
import { toast } from "sonner";
import { useIsManager } from "@/components/app-shell";
import { CV_ACCEPT, CvUploader } from "@/components/cv-uploader";
import { ReplyDraftButton } from "@/components/reply-draft";
import { EditPositionDialog } from "@/components/new-position-dialog";
import { ReportStatusBadge } from "@/components/status";
import { Callout, EmptyState, PageHeader, useConfirm } from "@/components/ui/blocks";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/overlays";
import { Badge, Section, Skeleton } from "@/components/ui/primitives";
import { api, errorMessage, fileUrl, upload } from "@/lib/api-client";
import { candidateRank, isBusy } from "@/lib/attention";
import { useAction, usePosition } from "@/lib/queries";
import type { Candidate, PositionDetail } from "@/lib/types";
import { formatDate, formatEta, formatRelative, plural } from "@/lib/utils";

export default function PositionPage() {
  const { id } = useParams<{ id: string }>();
  const { data: p, isPending, isError, error } = usePosition(id);

  if (isPending) return <PositionSkeleton />;
  if (isError || !p) {
    return (
      <EmptyState
        icon={Users}
        title="This position is not available to you"
        description={errorMessage(error)}
        action={
          <Button asChild>
            <Link href="/positions">Back to positions</Link>
          </Button>
        }
      />
    );
  }
  return <Position p={p} />;
}

function startDownload(url: string) {
  const a = document.createElement("a");
  a.href = url;
  a.download = "";
  document.body.appendChild(a);
  a.click();
  a.remove();
}

function Position({ p }: { p: PositionDetail }) {
  const id = p.id;
  const router = useRouter();
  const confirm = useConfirm();
  const isManager = useIsManager();
  const [uploaderOpen, setUploaderOpen] = useState(p.candidates === 0);
  const [dropped, setDropped] = useState<{ files: File[]; at: number } | null>(null);
  const [dragging, setDragging] = useState(false);
  const dragDepth = useRef(0);
  const [editOpen, setEditOpen] = useState(false);
  const regenerateAll = useAction(() => api.post<{ queued: number }>(`/positions/${id}/regenerate`));
  const remove = useAction(() => api.delete(`/positions/${id}`));

  const candidates = [...p.candidate_list].sort((a, b) => candidateRank(a) - candidateRank(b));
  const working = p.candidate_list.filter(isBusy);
  const lastEta = Math.max(0, ...working.map((c) => c.report?.eta_seconds ?? 0));
  const ready = p.candidate_list.filter((c) => c.report?.status === "ready");
  const downloaded = ready.filter((c) => c.report?.downloaded_at).length;
  const versions = [...new Set(ready.map((c) => c.report!.template_version_number))];
  const missing = p.candidate_list.filter((c) => c.report?.status !== "ready");

  async function onDownloadAll() {
    const incomplete = missing.length > 0;
    const mixed = versions.length > 1;
    if (incomplete || mixed) {
      const ok = await confirm({
        title: `Download ${ready.length} of ${p.candidates} reports?`,
        description: incomplete
          ? "The shortlist is not complete. These candidates are not included:"
          : "The reports use different template versions, so they will not look the same.",
        details: (
          <div className="space-y-3">
            {incomplete && (
              <ul className="space-y-1">
                {missing.map((c) => (
                  <li key={c.id} className="flex justify-between gap-4">
                    <span className="font-semibold">{c.name}</span>
                    <span className="text-muted-foreground">{missingReason(c)}</span>
                  </li>
                ))}
              </ul>
            )}
            {mixed && (
              <p className="text-muted-foreground">
                Template versions included: {versions.map((v) => `v${v}`).join(", ")}. Generate the earlier ones again first to send a
                consistent set.
              </p>
            )}
          </div>
        ),
        confirmLabel: `Download ${plural(ready.length, "report")}`,
      });
      if (!ok) return;
    }
    startDownload(fileUrl(`/positions/${id}/reports.zip`));
  }

  async function onRegenerateAll() {
    const ok = await confirm({
      title: "Generate the earlier reports again?",
      description: "Reports made with an earlier template or from an earlier CV are prepared again with the template in use.",
      confirmLabel: "Generate again",
    });
    if (!ok) return;
    try {
      const { queued } = await regenerateAll.mutateAsync(undefined);
      toast.success(`${plural(queued, "report")} will be prepared again`);
    } catch (e) {
      toast.error(errorMessage(e));
    }
  }

  async function onDelete() {
    const ok = await confirm({
      title: `Delete “${p.job_title}”?`,
      description: `${plural(p.candidates, "candidate")} with their CVs and reports are deleted permanently. This cannot be undone.`,
      confirmLabel: "Delete position",
      tone: "danger",
    });
    if (!ok) return;
    try {
      await remove.mutateAsync(undefined);
      toast.success("Position deleted");
      router.replace("/positions");
    } catch (e) {
      toast.error(errorMessage(e));
    }
  }

  const hasFiles = (e: React.DragEvent) => Array.from(e.dataTransfer.types).includes("Files");

  return (
    <div
      onDragEnter={(e) => {
        if (!hasFiles(e)) return;
        dragDepth.current += 1;
        setDragging(true);
      }}
      onDragLeave={(e) => {
        if (!hasFiles(e)) return;
        dragDepth.current = Math.max(0, dragDepth.current - 1);
        if (dragDepth.current === 0) setDragging(false);
      }}
      onDragOver={(e) => hasFiles(e) && e.preventDefault()}
      onDrop={(e) => {
        if (!hasFiles(e)) return;
        e.preventDefault();
        dragDepth.current = 0;
        setDragging(false);
        setUploaderOpen(true);
        setDropped({ files: Array.from(e.dataTransfer.files), at: Date.now() });
      }}
    >
      {dragging && (
        <div aria-hidden className="pointer-events-none fixed inset-0 z-40 grid place-items-center bg-primary/10 p-8">
          <div className="rounded-lg border-2 border-dashed border-primary bg-background px-8 py-6 text-center shadow-lg">
            <p className="font-serif text-section font-bold text-primary">Drop the CVs to add them</p>
            <p className="mt-1 text-small text-muted-foreground">
              {p.job_title} · {p.hiring_company}
            </p>
          </div>
        </div>
      )}

      <PageHeader
        breadcrumbs={[{ label: "Positions", href: "/positions" }, { label: p.job_title }]}
        title={p.job_title}
        meta={
          <>
            <span className="font-semibold text-foreground">{p.hiring_company}</span>
            <span>
              Created {formatDate(p.created_at, false)} by {p.created_by}
            </span>
          </>
        }
        actions={
          <>
            {!uploaderOpen && (
              <Button onClick={() => setUploaderOpen(true)}>
                <FileUp /> Add CVs
              </Button>
            )}
            {ready.length > 0 && (
              <Button variant="primary" onClick={onDownloadAll}>
                <Download />
                {missing.length ? `Download ${ready.length} of ${p.candidates} reports` : `Download all ${plural(ready.length, "report")}`}
              </Button>
            )}
            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <Button size="icon" aria-label="More actions for this position">
                  <MoreHorizontal />
                </Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent>
                <DropdownMenuItem onSelect={() => setEditOpen(true)}>
                  <Pencil /> Edit details
                </DropdownMenuItem>
                {(p.outdated > 0 || p.mixed_versions) && (
                  <DropdownMenuItem onSelect={onRegenerateAll}>
                    <RefreshCw /> Generate earlier reports again
                  </DropdownMenuItem>
                )}
                {isManager && (
                  <>
                    <DropdownMenuSeparator />
                    <DropdownMenuItem tone="danger" onSelect={onDelete}>
                      <Trash2 /> Delete position
                    </DropdownMenuItem>
                  </>
                )}
              </DropdownMenuContent>
            </DropdownMenu>
          </>
        }
      />
      <EditPositionDialog position={p} open={editOpen} onOpenChange={setEditOpen} />

      <div className="space-y-8">
        {(p.outdated > 0 || p.mixed_versions) && (
          <Callout
            tone="warning"
            title={p.outdated > 0 ? `${plural(p.outdated, "report")} made with an earlier template` : "Reports use different template versions"}
            action={
              <Button size="sm" onClick={onRegenerateAll} loading={regenerateAll.isPending}>
                <RefreshCw /> Generate again
              </Button>
            }
          >
            A position&apos;s reports go to the hiring company together, so they should all use the template in use.
          </Callout>
        )}

        {working.length > 0 && (
          <Callout tone="info" title={`${plural(working.length, "report")} being prepared`}>
            CVs are read one after another{lastEta ? `; all should be ready in ${formatEta(lastEta)}` : ""}. You can leave this page; the
            work continues.{" "}
            <Link href="/queue" className="font-semibold text-foreground underline underline-offset-4">
              See the queue
            </Link>
          </Callout>
        )}

        {uploaderOpen && (
          <Section
            id="add-cvs"
            title="Add CVs"
            description="Each CV becomes a candidate with their own report. You can also drop the files anywhere on this page."
            actions={
              p.candidates > 0 && (
                <Button size="sm" variant="ghost" onClick={() => setUploaderOpen(false)}>
                  <X /> Close
                </Button>
              )
            }
          >
            <div className="pt-4">
              <CvUploader
                positionId={p.id}
                existingFilenames={p.candidate_list.map((c) => c.cv_filename ?? "")}
                incoming={dropped}
                onUploaded={() => p.candidates > 0 && setUploaderOpen(false)}
              />
            </div>
          </Section>
        )}

        <Section
          id="candidates"
          title={`Candidates · ${p.candidates}`}
          actions={
            p.candidates > 0 && (
              <span className="text-small text-muted-foreground">
                {p.ready} ready{downloaded ? ` · ${downloaded} downloaded` : ""}
              </span>
            )
          }
        >
          {p.candidate_list.length === 0 ? (
            <p className="py-6 text-small text-muted-foreground">No candidates yet. Add their CVs above; each one becomes a candidate.</p>
          ) : (
            <>
              {p.duplicates.map((g) => (
                <DuplicateNotice key={g.candidate_ids.join("-")} positionId={p.id} group={g} candidates={p.candidate_list} />
              ))}
              <ul className="divide-y">
                {candidates.map((c) => (
                  <CandidateRow key={c.id} candidate={c} isManager={isManager} />
                ))}
              </ul>
            </>
          )}
        </Section>
      </div>
    </div>
  );
}

/**
 * One notice per person who seems to be here twice, with what to do about it: keep the newer
 * CV as the person's latest version, remove a document that is not a CV (managers only), or say they are
 * different people (the notice then stays away).
 */
function DuplicateNotice({
  positionId,
  group,
  candidates,
}: {
  positionId: number;
  group: PositionDetail["duplicates"][number];
  candidates: Candidate[];
}) {
  const confirm = useConfirm();
  const members = group.candidate_ids
    .map((id) => candidates.find((c) => c.id === id))
    .filter((c): c is Candidate => !!c)
    .sort((a, b) => a.created_at.localeCompare(b.created_at));
  const documents = members.filter((c) => c.report?.status === "needs_attention");
  const cvs = members.filter((c) => c.report?.status !== "needs_attention");
  const busy = members.some(isBusy);
  const [first, ...later] = cvs;

  const merge = useAction(async () => {
    for (const c of later) await api.post(`/candidates/${first.id}/merge`, { other_id: c.id });
  });
  const dismiss = useAction(() => api.post(`/positions/${positionId}/duplicates/dismiss`, { candidate_ids: group.candidate_ids }));
  const isManager = useIsManager();
  const removeDoc = useAction((id: number) => api.delete(`/candidates/${id}`));

  async function onMerge() {
    const ok = await confirm({
      title: `Keep ${first.name} as one candidate?`,
      description: `The later ${later.length === 1 ? "CV becomes" : "CVs become"} the latest version of ${first.name}'s CV, with ${
        later.length === 1 ? "its report" : "their reports"
      }. Nothing is read again, and every earlier CV and report stays in the candidate's history.`,
      confirmLabel: "Keep as one candidate",
    });
    if (!ok) return;
    try {
      await merge.mutateAsync(undefined);
      toast.success(`${first.name} is now one candidate`);
    } catch (e) {
      toast.error(errorMessage(e));
    }
  }

  async function onRemove(doc: Candidate) {
    const ok = await confirm({
      title: `Remove ${doc.cv_filename ?? "this document"}?`,
      description: "No report was made from it. The document is deleted permanently.",
      confirmLabel: "Remove document",
      tone: "danger",
    });
    if (!ok) return;
    try {
      await removeDoc.mutateAsync(doc.id);
      toast.success("Document removed");
    } catch (e) {
      toast.error(errorMessage(e));
    }
  }

  async function onDismiss() {
    try {
      await dismiss.mutateAsync(undefined);
      toast.success("Kept as different people");
    } catch (e) {
      toast.error(errorMessage(e));
    }
  }

  const reasons = group.reasons.join(" and ");
  return (
    <div className="mt-4 mb-2">
      <Callout tone="warning" title={`${members.length === 2 ? "These two" : `These ${members.length}`} may be the same person`}>
        <p>They have {reasons}.</p>
        <ul className="mt-2 space-y-1 text-foreground">
          {members.map((c) => (
            <li key={c.id} className="flex flex-wrap items-baseline gap-x-2">
              <span className="font-semibold">{c.name}</span>
              <span className="text-muted-foreground">
                {c.cv_filename} · uploaded {formatRelative(c.cv_uploaded_at ?? c.created_at)}
                {c.report?.status === "needs_attention" && " · not a CV"}
              </span>
            </li>
          ))}
        </ul>
        <div className="mt-3 flex flex-wrap gap-2">
          {cvs.length >= 2 && (
            <Button size="sm" onClick={onMerge} loading={merge.isPending} disabled={busy} title={busy ? "Wait until the reports are prepared" : undefined}>
              Keep as one candidate
            </Button>
          )}
          {isManager &&
            cvs.length >= 1 &&
            documents.map((d) => (
              <Button key={d.id} size="sm" onClick={() => onRemove(d)} loading={removeDoc.isPending && removeDoc.variables === d.id}>
                <Trash2 /> Remove {d.cv_filename ?? "the document"}
              </Button>
            ))}
          <Button size="sm" variant="ghost" onClick={onDismiss} loading={dismiss.isPending}>
            They are different people
          </Button>
        </div>
        {busy && cvs.length >= 2 && <p className="mt-2 text-caption">They can be kept as one once their reports are prepared.</p>}
      </Callout>
    </div>
  );
}

function missingReason(c: Candidate) {
  switch (c.report?.status) {
    case "queued":
    case "processing":
      return "Being prepared";
    case "needs_attention":
      return "No report: not a CV";
    case "failed":
      return "Failed";
    default:
      return "No report";
  }
}

function ordinal(n: number) {
  const s = ["th", "st", "nd", "rd"];
  const v = n % 100;
  return n + (s[(v - 20) % 10] || s[v] || s[0]);
}

function CandidateRow({ candidate: c, isManager }: { candidate: Candidate; isManager: boolean }) {
  const confirm = useConfirm();
  const fileInput = useRef<HTMLInputElement>(null);
  const r = c.report;
  const working = isBusy(c);
  const noReport = r?.status === "needs_attention" || r?.status === "failed";
  const regenerate = useAction(() => api.post(`/candidates/${c.id}/regenerate`));
  const remove = useAction(() => api.delete(`/candidates/${c.id}`));
  const cancel = useAction(() => api.post(`/reports/${r!.id}/cancel`));
  const newCv = useAction((f: File) => upload(`/candidates/${c.id}/cv`, "file", [f]));

  async function run(action: () => Promise<unknown>, success: string) {
    try {
      await action();
      toast.success(success);
    } catch (e) {
      toast.error(errorMessage(e));
    }
  }

  async function onRemove() {
    const ok = await confirm({
      title: `Delete ${c.name}?`,
      description: "Their CVs and reports are deleted permanently. This cannot be undone.",
      confirmLabel: "Delete candidate",
      tone: "danger",
    });
    if (ok) await run(() => remove.mutateAsync(undefined), `${c.name} deleted`);
  }

  async function onCancel() {
    const ok = await confirm({
      title: `Take ${c.name} out of the queue?`,
      description:
        c.report_count > 1
          ? "This report is not prepared. The earlier report stays as it is."
          : "Nothing has been read yet. The candidate and the uploaded CV are removed.",
      confirmLabel: "Take out of the queue",
    });
    if (ok) await run(() => cancel.mutateAsync(undefined), "Taken out of the queue");
  }

  const retrying = r?.status === "queued" && !!r.message;
  const warnings = r?.status === "ready" ? r.warnings : [];

  return (
    <li className="relative -mx-3 grid gap-x-6 gap-y-3 rounded-md px-3 py-4 transition-colors hover:bg-raised md:grid-cols-[minmax(0,1fr)_minmax(0,1.6fr)_11.5rem] md:items-start">
      <div className="min-w-0">
        {/* The name's link covers the whole row, like the rows of every other list; controls sit above it. */}
        <Link href={`/candidates/${c.id}`} className="font-semibold text-foreground after:absolute after:inset-0 after:rounded-md hover:text-primary">
          {c.name}
        </Link>
        <p className="truncate text-small text-muted-foreground">
          {c.cv_filename}
          {c.cv_version > 1 && ` · CV version ${c.cv_version}`}
        </p>
        {r?.other_position && (
          <Badge tone="warning" className="mt-1.5">
            For another position
          </Badge>
        )}
      </div>

      <div className="min-w-0 space-y-1.5 text-small">
        {r ? (
          <>
            <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1">
              <ReportStatusBadge status={r.status} retrying={retrying} />
              {working && r.eta_seconds != null && (
                <span className="tabular text-muted-foreground">
                  {r.status === "queued" && r.queue_ahead ? `${ordinal(r.queue_ahead + 1)} in the queue · ` : ""}
                  {formatEta(r.eta_seconds)}
                </span>
              )}
              {r.status === "ready" && (
                <span className="text-muted-foreground">
                  Template v{r.template_version_number} · {formatRelative(r.finished_at)}
                  {r.downloaded_at && <> · downloaded {formatRelative(r.downloaded_at)}</>}
                </span>
              )}
            </div>
            {r.message && <p className={noReport ? "text-foreground" : "text-muted-foreground"}>{r.message}</p>}
            {c.outdated && (
              <p className="font-semibold text-warning-foreground">
                {r.cv_version < c.cv_version ? "Made from an earlier CV" : "Made with an earlier template"}. Generate it again to update it.
              </p>
            )}
            {warnings.length > 0 && (
              <p className="flex gap-1.5 text-warning-foreground">
                <CircleAlert aria-hidden className="mt-0.5 size-4 shrink-0" />
                <span>
                  <span className="font-semibold">Check before sending:</span> {warnings[0]}
                  {warnings.length > 1 && (
                    <>
                      {" "}
                      <Link href={`/candidates/${c.id}`} className="relative z-10 font-semibold underline underline-offset-4">
                        {warnings.length - 1} more
                      </Link>
                    </>
                  )}
                </span>
              </p>
            )}
            {noReport && (
              <div className="relative z-10 flex flex-wrap gap-2 pt-1">
                {r.reply && <ReplyDraftButton draft={r.reply} candidate={c.name} />}
                {r.status === "needs_attention" ? (
                  <Button size="sm" onClick={() => fileInput.current?.click()} loading={newCv.isPending}>
                    <FileUp /> Upload the CV
                  </Button>
                ) : (
                  <Button size="sm" onClick={() => run(() => regenerate.mutateAsync(undefined), "The report will be prepared again")} loading={regenerate.isPending}>
                    <RefreshCw /> Try again
                  </Button>
                )}
                {isManager && (
                  <Button size="sm" variant="danger-ghost" onClick={onRemove}>
                    <Trash2 /> Delete candidate
                  </Button>
                )}
              </div>
            )}
          </>
        ) : (
          <span className="text-muted-foreground">No report</span>
        )}
      </div>

      <div className="relative z-10 flex items-center gap-1.5 md:justify-end">
        {r?.status === "ready" && (
          <Button size="sm" variant={r.downloaded_at ? "secondary" : "primary"} asChild>
            <a href={fileUrl(`/reports/${r.id}/download`)} download aria-label={`Download the report on ${c.name}`}>
              <Download /> Report
            </a>
          </Button>
        )}
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button size="icon-sm" variant="ghost" aria-label={`More actions for ${c.name}`}>
              <MoreHorizontal />
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent>
            {r?.status === "queued" && (isManager || c.report_count > 1) && (
              <DropdownMenuItem onSelect={onCancel}>
                <Undo2 /> Take out of the queue
              </DropdownMenuItem>
            )}
            {!noReport && (
              <DropdownMenuItem disabled={working} onSelect={() => run(() => regenerate.mutateAsync(undefined), `${c.name}: the report will be prepared again`)}>
                <RefreshCw /> Generate again
              </DropdownMenuItem>
            )}
            <DropdownMenuItem disabled={working} onSelect={() => fileInput.current?.click()}>
              <FileUp /> Upload updated CV
            </DropdownMenuItem>
            {isManager && (
              <>
                <DropdownMenuSeparator />
                <DropdownMenuItem tone="danger" onSelect={onRemove}>
                  <Trash2 /> Delete candidate
                </DropdownMenuItem>
              </>
            )}
          </DropdownMenuContent>
        </DropdownMenu>
        <ChevronRight aria-hidden className="hidden size-4 text-subtle-foreground md:block" />
        <input
          ref={fileInput}
          type="file"
          accept={CV_ACCEPT}
          className="sr-only"
          tabIndex={-1}
          aria-label={`Updated CV for ${c.name}`}
          onChange={(e) => {
            const f = e.target.files?.[0];
            e.target.value = "";
            if (f) run(() => newCv.mutateAsync(f), `New CV for ${c.name}: the report is being prepared`);
          }}
        />
      </div>
    </li>
  );
}

function PositionSkeleton() {
  return (
    <div aria-busy className="space-y-6">
      <Skeleton className="h-4 w-40" />
      <Skeleton className="h-9 w-80" />
      <Skeleton className="h-4 w-64" />
      <Skeleton className="mt-8 h-6 w-48" />
      <Skeleton className="h-16" />
      <Skeleton className="h-16" />
    </div>
  );
}
