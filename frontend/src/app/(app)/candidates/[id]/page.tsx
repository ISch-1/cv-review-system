"use client";

import { Download, FileText, FileUp, MoreHorizontal, RefreshCw, Trash2, Undo2, UserRound } from "lucide-react";
import { useParams, useRouter } from "next/navigation";
import { useRef, useState } from "react";
import { toast } from "sonner";
import { useIsManager } from "@/components/app-shell";
import { ReplyDraftButton } from "@/components/reply-draft";
import { CV_ACCEPT } from "@/components/cv-uploader";
import { DocxPreview } from "@/components/docx-preview";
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
import { Section, Skeleton, Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/primitives";
import { api, errorMessage, fileUrl, upload } from "@/lib/api-client";
import { useAction, useCandidate } from "@/lib/queries";
import type { CandidateDetail, CvFile, Report } from "@/lib/types";
import { useWide } from "@/lib/use-wide";
import { cn, formatDate, formatEta, formatRelative } from "@/lib/utils";

export default function CandidatePage() {
  const { id } = useParams<{ id: string }>();
  const { data: c, isPending, isError, error } = useCandidate(id);
  if (isPending) {
    return (
      <div className="space-y-4" aria-busy>
        <Skeleton className="h-4 w-56" />
        <Skeleton className="h-9 w-72" />
        <Skeleton className="h-[60vh]" />
      </div>
    );
  }
  if (isError || !c) {
    return <EmptyState icon={UserRound} title="This candidate is not available to you" description={errorMessage(error)} />;
  }
  return <Candidate c={c} />;
}

function Candidate({ c }: { c: CandidateDetail }) {
  const router = useRouter();
  const confirm = useConfirm();
  const isManager = useIsManager();
  const wide = useWide();
  const latest = c.reports[0];
  const noReport = latest?.status === "needs_attention" || latest?.status === "failed";
  const [tab, setTab] = useState(latest?.status === "needs_attention" ? "cv" : "report");
  const [reportId, setReportId] = useState<number | null>(null);
  const [cvId, setCvId] = useState<number | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const regenerate = useAction(() => api.post(`/candidates/${c.id}/regenerate`));
  const newCv = useAction((f: File) => upload(`/candidates/${c.id}/cv`, "file", [f]));
  const remove = useAction(() => api.delete(`/candidates/${c.id}`));
  const cancel = useAction(() => api.post(`/reports/${latest!.id}/cancel`));

  const ready = c.reports.filter((r) => r.status === "ready");
  const shown = ready.find((r) => r.id === reportId) ?? ready[0];
  const cv = c.cv_files.find((f) => f.id === cvId) ?? c.cv_files[0];
  const working = latest && (latest.status === "queued" || latest.status === "processing");

  async function run(action: () => Promise<unknown>, success: string) {
    try {
      await action();
      toast.success(success);
      return true;
    } catch (e) {
      toast.error(errorMessage(e));
      return false;
    }
  }

  async function onRemove() {
    const ok = await confirm({
      title: `Delete ${c.name}?`,
      description: "Their CVs and reports are deleted permanently. This cannot be undone.",
      confirmLabel: "Delete candidate",
      tone: "danger",
    });
    if (ok && (await run(() => remove.mutateAsync(undefined), `${c.name} deleted`))) {
      router.replace(`/positions/${c.position_id}`);
    }
  }

  async function onCancel() {
    const ok = await confirm({
      title: "Take this report out of the queue?",
      description:
        c.reports.length > 1
          ? "This report is not prepared. The earlier report stays as it is."
          : "Nothing has been read yet. The candidate and the uploaded CV are removed.",
      confirmLabel: "Take out of the queue",
    });
    if (!ok) return;
    if ((await run(() => cancel.mutateAsync(undefined), "Taken out of the queue")) && c.reports.length === 1) {
      router.replace(`/positions/${c.position_id}`);
    }
  }

  const uploadCv = () => fileInput.current?.click();
  const generateAgain = () => run(() => regenerate.mutateAsync(undefined), "The report will be prepared again");

  const primary =
    latest?.status === "needs_attention" ? (
      <Button variant="primary" onClick={uploadCv} loading={newCv.isPending}>
        <FileUp /> Upload the CV
      </Button>
    ) : latest?.status === "failed" ? (
      <Button variant="primary" onClick={generateAgain} loading={regenerate.isPending}>
        <RefreshCw /> Try again
      </Button>
    ) : shown ? (
      <Button variant="primary" asChild>
        <a href={fileUrl(`/reports/${shown.id}/download`)} download>
          <Download /> Download report
        </a>
      </Button>
    ) : null;

  const report = (
    <ReportPane
      report={shown}
      latest={latest}
      working={!!working}
      height={wide ? "calc(100vh - 16rem)" : "78vh"}
    />
  );
  const cvView = <CvPane cv={cv} height={wide ? "calc(100vh - 16rem)" : "78vh"} />;

  return (
    <>
      <PageHeader
        breadcrumbs={[
          { label: "Positions", href: "/positions" },
          { label: c.position_title, href: `/positions/${c.position_id}` },
          { label: c.name },
        ]}
        title={c.name}
        meta={
          <>
            <span>
              Candidate for <span className="font-semibold text-foreground">{c.position_title}</span> · {c.hiring_company}
            </span>
            {latest && <ReportStatusBadge status={latest.status} retrying={latest.status === "queued" && !!latest.message} />}
            {shown?.downloaded_at && <span>Downloaded {formatRelative(shown.downloaded_at)}</span>}
          </>
        }
        actions={
          <>
            {!noReport && (
              <Button disabled={working} onClick={uploadCv} loading={newCv.isPending}>
                <FileUp /> Upload updated CV
              </Button>
            )}
            {primary}
            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <Button size="icon" aria-label={`More actions for ${c.name}`}>
                  <MoreHorizontal />
                </Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent>
                {latest?.status === "queued" && (isManager || c.reports.length > 1) && (
                  <DropdownMenuItem onSelect={onCancel}>
                    <Undo2 /> Take out of the queue
                  </DropdownMenuItem>
                )}
                {!noReport && (
                  <DropdownMenuItem disabled={working} onSelect={generateAgain}>
                    <RefreshCw /> Generate again
                  </DropdownMenuItem>
                )}
                {noReport && (
                  <DropdownMenuItem onSelect={uploadCv}>
                    <FileUp /> Upload updated CV
                  </DropdownMenuItem>
                )}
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
            <input
              ref={fileInput}
              type="file"
              accept={CV_ACCEPT}
              className="sr-only"
              tabIndex={-1}
              aria-label="Updated CV"
              onChange={(e) => {
                const f = e.target.files?.[0];
                e.target.value = "";
                if (f) run(() => newCv.mutateAsync(f), "New CV added; the report is being prepared");
              }}
            />
          </>
        }
      />

      {latest && working && (
        <div className="mb-6">
          <Callout tone="info" title="The report is being prepared">
            {latest.eta_seconds != null && <>It should be ready in {formatEta(latest.eta_seconds)}. </>}
            {latest.message ?? "The CV is read and the template filled in; you can leave this page."}
          </Callout>
        </div>
      )}
      {latest && noReport && (
        <div className="mb-6">
          <Callout
            tone={latest.status === "failed" ? "danger" : "warning"}
            title={latest.message ?? "No report was made."}
            action={latest.reply ? <ReplyDraftButton draft={latest.reply} candidate={c.name} /> : undefined}
          >
            {latest.status === "needs_attention"
              ? latest.reply
                ? "Ask them for their CV, then upload it here to get a report."
                : "Upload the candidate's CV to get a report."
              : "Try again; if it fails again, upload the CV once more."}
          </Callout>
        </div>
      )}

      {wide ? (
        <div className="grid grid-cols-2 gap-6">
          <Pane title="Report" hint={shown ? reportLabel(shown) : undefined}>
            {report}
          </Pane>
          <Pane title="CV" hint={cv ? `Version ${cv.version} · ${cv.filename}` : undefined}>
            {cvView}
          </Pane>
        </div>
      ) : (
        <Tabs value={tab} onValueChange={setTab} className="min-w-0">
          <TabsList>
            <TabsTrigger value="report">
              <FileText /> Report
            </TabsTrigger>
            <TabsTrigger value="cv">
              <UserRound /> {noReport ? "Uploaded document" : "CV"}
            </TabsTrigger>
          </TabsList>
          <TabsContent value="report">{report}</TabsContent>
          <TabsContent value="cv">{cvView}</TabsContent>
        </Tabs>
      )}

      <Section id="history" title="History" className="mt-10">
        <div className="grid gap-8 pt-3 md:grid-cols-2">
          <div>
            <h3 className="text-small font-semibold">Reports</h3>
            <ul className="mt-2 space-y-1">
              {c.reports.map((r) => {
                const selected = shown?.id === r.id;
                return (
                  <li key={r.id}>
                    <button
                      disabled={r.status !== "ready"}
                      onClick={() => {
                        setReportId(r.id);
                        setTab("report");
                      }}
                      aria-pressed={selected}
                      className={cn(
                        "flex w-full flex-wrap items-center gap-x-3 gap-y-1 rounded-md px-3 py-2 text-left transition-colors disabled:cursor-default",
                        selected ? "bg-primary-soft" : "enabled:hover:bg-raised",
                      )}
                    >
                      <ReportStatusBadge status={r.status} />
                      <span className="tabular text-small text-muted-foreground">{reportLabel(r)}</span>
                    </button>
                  </li>
                );
              })}
            </ul>
          </div>
          <div>
            <h3 className="text-small font-semibold">CV versions</h3>
            <ul className="mt-2 space-y-1">
              {c.cv_files.map((f) => {
                const selected = cv?.id === f.id;
                return (
                  <li key={f.id}>
                    <button
                      onClick={() => {
                        setCvId(f.id);
                        setTab("cv");
                      }}
                      aria-pressed={selected}
                      className={cn("w-full rounded-md px-3 py-2 text-left transition-colors", selected ? "bg-primary-soft" : "hover:bg-raised")}
                    >
                      <span className="block text-small font-semibold">Version {f.version}</span>
                      <span className="block truncate text-small text-muted-foreground">
                        {f.filename} · {formatDate(f.uploaded_at)}
                      </span>
                    </button>
                  </li>
                );
              })}
            </ul>
          </div>
        </div>
      </Section>
    </>
  );
}

function reportLabel(r: Report) {
  return `Template v${r.template_version_number} · CV version ${r.cv_version} · ${formatRelative(r.finished_at ?? r.created_at)}`;
}

function Pane({ title, hint, children }: { title: string; hint?: string; children: React.ReactNode }) {
  return (
    <section className="min-w-0">
      <div className="mb-3 flex items-baseline justify-between gap-3 border-b border-rule pb-1.5">
        <h2 className="font-serif text-section font-bold text-primary">{title}</h2>
        {hint && <p className="truncate text-caption text-muted-foreground">{hint}</p>}
      </div>
      {children}
    </section>
  );
}

function ReportPane({ report, latest, working, height }: { report?: Report; latest?: Report; working: boolean; height: string }) {
  if (!report) {
    return (
      <div className="rounded-lg border">
        <EmptyState
          icon={FileText}
          title={latest?.status === "needs_attention" ? "No report was made from this document" : "No report yet"}
          description={working ? "It appears here as soon as it is ready." : latest?.status === "failed" ? "The last attempt failed." : undefined}
        />
      </div>
    );
  }
  return (
    <>
      {report.warnings.length > 0 && (
        <div className="mb-3">
          <Callout tone="warning" title="Check before sending">
            <ul className="list-disc space-y-0.5 pl-4">
              {report.warnings.map((w) => (
                <li key={w}>{w}</li>
              ))}
            </ul>
          </Callout>
        </div>
      )}
      <DocxPreview url={fileUrl(`/reports/${report.id}/download`)} height={height} label="Report preview" />
      <p className="mt-2 text-caption text-muted-foreground">Browser preview. Word shows the final layout; comments are completed there.</p>
    </>
  );
}

function CvPane({ cv, height }: { cv?: CvFile; height: string }) {
  if (!cv) return null;
  if (cv.kind === "docx") {
    return (
      <>
        <DocxPreview url={fileUrl(`/cv-files/${cv.id}`)} height={height} label={`CV ${cv.filename}`} />
        <p className="mt-2 text-caption text-muted-foreground">
          Word CV, as the browser draws it.{" "}
          <a href={fileUrl(`/cv-files/${cv.id}`)} download={cv.filename} className="text-primary underline underline-offset-4">
            Download the original
          </a>
        </p>
      </>
    );
  }
  return (
    <div className="overflow-hidden rounded-lg border bg-background">
      <iframe title={`CV ${cv.filename}`} src={`${fileUrl(`/cv-files/${cv.id}`)}#navpanes=0&view=FitH`} className="w-full" style={{ height }} />
    </div>
  );
}
