"use client";

import { CheckCircle2, Download, Eye, EyeOff, FileText, Info, Lock, Minus, Plus, Power, ScanText, XCircle } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";
import { useIsManager } from "@/components/app-shell";
import { DocxPreview, type Highlight } from "@/components/docx-preview";
import { TemplateStatusBadge } from "@/components/status";
import { TemplateTrialPanel } from "@/components/template-trial";
import { useActivationConfirm } from "@/components/template-activation";
import { TemplateSteps } from "@/components/template-steps";
import { Callout, EmptyState, PageHeader, useConfirm } from "@/components/ui/blocks";
import { Button } from "@/components/ui/button";
import { Badge, Section, Segmented, Skeleton } from "@/components/ui/primitives";
import { api, errorMessage, fileUrl } from "@/lib/api-client";
import { useAction, useTemplate } from "@/lib/queries";
import type { FieldReview, MissingPolicy, TemplateDetail } from "@/lib/types";
import { useWide } from "@/lib/use-wide";
import { cn, formatDate } from "@/lib/utils";

const SOURCES: Record<string, string> = {
  cv: "The CV",
  position_title: "The position: job title",
  hiring_company: "The position: hiring company",
  report_date: "The report's date",
  prepared_by: "The reviewer preparing it",
};

function missingText(policy: MissingPolicy, isList: boolean) {
  if (isList) return policy === "keep_label" ? "Keep the section heading" : "Remove the whole section";
  return policy === "keep_label" ? "Keep the label, leave it blank" : "Remove the whole line";
}

/** The first plain sentence describes the field; the rest are reading rules written for the AI. */
const RULE = /^(null|never|do not|don't|return|leave|if |omit|only |exclude|include|copy|write|use |keep )/i;
function splitDescription(text: string) {
  const safe = text.replace(/\b(e\.g|i\.e|etc)\./gi, (m) => m.replaceAll(".", "\u2024"));
  const sentences = (safe.match(/[^.!?]+[.!?]*/g) ?? []).map((s) => s.trim().replaceAll("\u2024", ".")).filter(Boolean);
  const human = sentences[0] && !RULE.test(sentences[0]) ? sentences[0] : "";
  return { human, rules: sentences.slice(human ? 1 : 0).join(" ") };
}

/** A line of the template, with placeholder runs (XXXX, ____, ….) shown as a blank. */
function Snippet({ text }: { text: string }) {
  const parts = text.split(/(X{3,}|_{3,}|\.{4,}|…{2,})/);
  return (
    <span className="line-clamp-2">
      {parts.map((part, i) =>
        /^(X{3,}|_{3,}|\.{4,}|…{2,})$/.test(part) ? (
          <span key={i} className="mx-0.5 inline-block rounded-sm bg-muted px-1 text-caption font-semibold text-muted-foreground">
            blank
          </span>
        ) : (
          <span key={i}>{part}</span>
        ),
      )}
    </span>
  );
}

/**
 * Where a field is in the preview, which fills every field with ‹its label›. A list is found by
 * its section heading; a field inside a list only within that list's section, because names
 * such as "Period" repeat in every section.
 */
function highlightOf(fields: FieldReview[], path: string): Highlight | null {
  const [top, ...rest] = path.split(".");
  const index = fields.findIndex((f) => f.path === top);
  if (index < 0) return null;
  const list = fields[index];
  if (!rest.length) return list.kind === "list" ? { text: list.label } : { text: `‹${list.label}›` };
  const field = findField(list.fields, path);
  if (!field) return null;
  const next = fields.slice(index + 1).find((f) => f.kind === "list");
  const token = field.kind === "list" ? field.label : `‹${field.label}›`;
  return { text: token, after: list.label, before: next?.label };
}

export default function TemplateReviewPage() {
  const { id } = useParams<{ id: string }>();
  const isManager = useIsManager();
  const { data: t, isPending, isError, error } = useTemplate(id);
  if (!isManager) return <EmptyState icon={Lock} title="For managers" description="Only managers can review templates." />;
  if (isPending) {
    return (
      <div className="space-y-4" aria-busy>
        <Skeleton className="h-9 w-72" />
        <Skeleton className="h-20" />
        <Skeleton className="h-96" />
      </div>
    );
  }
  if (isError || !t) return <EmptyState icon={FileText} title="This template is not available" description={errorMessage(error)} />;
  return <Review t={t} />;
}

const PREVIEW_OPTIONS: { value: "fields" | "cv"; label: string }[] = [
  { value: "fields", label: "Field names" },
  { value: "cv", label: "A real CV" },
];

function Review({ t }: { t: TemplateDetail }) {
  const id = t.id;
  const router = useRouter();
  const confirm = useConfirm();
  const confirmActivation = useActivationConfirm();
  const wide = useWide();
  const [selected, setSelected] = useState<string | null>(null);
  const [showPreview, setShowPreview] = useState(false);
  const [previewOf, setPreviewOf] = useState<"fields" | "cv">("fields");
  const setPolicy = useAction(({ path, policy }: { path: string; policy: MissingPolicy }) =>
    api.put<TemplateDetail>(`/templates/${id}/policies`, { policies: { [path]: policy } }),
  );
  const confirmIt = useAction((activate: boolean) => api.post(`/templates/${id}/confirm?activate=${activate}`));
  const cancel = useAction(() => api.post(`/templates/${id}/cancel`));
  const activate = useAction(() => api.post(`/templates/${id}/activate`));

  const reviewing = t.status === "review";
  const inProgress = t.status === "analyzing" || reviewing || t.status === "failed";
  const previewable = t.fields.length > 0;
  const previewOn = previewable && (wide || showPreview);
  // A real CV can fill a template that was read and not discarded.
  const trialable = previewable && (reviewing || t.status === "confirmed");

  async function run(action: () => Promise<unknown>, success: string, after?: () => void) {
    try {
      await action();
      toast.success(success);
      after?.();
    } catch (e) {
      toast.error(errorMessage(e));
    }
  }

  async function onConfirm(andActivate: boolean) {
    const ok = andActivate
      ? await confirmActivation({ templateId: id, number: null, confirmFirst: true })
      : await confirm({
          title: "Confirm as a new version?",
          description: "It is kept as the next numbered version but not used yet. You can put it in use later from Templates.",
          confirmLabel: "Confirm version",
        });
    if (ok) await run(() => confirmIt.mutateAsync(andActivate), andActivate ? "The new template is in use" : "Confirmed as a new version");
  }

  async function onActivate() {
    if (await confirmActivation({ templateId: id, number: t.number })) {
      await run(() => activate.mutateAsync(undefined), `Version ${t.number} is now in use`);
    }
  }

  async function onCancel() {
    const ok = await confirm({
      title: "Cancel this template?",
      description: "It will not be used for reports. You can upload it again later.",
      confirmLabel: "Cancel template",
      tone: "danger",
    });
    if (ok) await run(() => cancel.mutateAsync(undefined), "Template cancelled", () => router.push("/templates"));
  }

  const selectedField = selected ? findField(t.fields, selected) : null;
  const highlight = selected ? highlightOf(t.fields, selected) : null;

  return (
    <>
      <PageHeader
        breadcrumbs={[{ label: "Templates", href: "/templates" }, { label: t.number ? `Version ${t.number}` : "New template" }]}
        title={t.number ? `Template version ${t.number}` : "New template"}
        meta={
          <>
            <TemplateStatusBadge status={t.status} active={t.is_active} />
            {t.is_active && <span>In use since {formatDate(t.activated_at, false)}</span>}
            {t.status === "confirmed" && !t.is_active && <span>Confirmed {formatDate(t.confirmed_at, false)}</span>}
            <span>{t.filename}</span>
            <span>
              Uploaded {formatDate(t.uploaded_at, false)} by {t.uploaded_by}
            </span>
          </>
        }
        actions={
          <>
            {previewable && !wide && (
              <Button onClick={() => setShowPreview((s) => !s)} aria-pressed={showPreview}>
                {showPreview ? <EyeOff /> : <Eye />} {showPreview ? "Hide preview" : "Show preview"}
              </Button>
            )}
            <Button variant="ghost" asChild>
              <a href={fileUrl(`/templates/${id}/file`)} download>
                <Download /> Original
              </a>
            </Button>
          </>
        }
      />

      {inProgress && (
        <div className="mb-8 rounded-lg border px-5 py-4">
          <TemplateSteps status={t.status} active={t.is_active} />
        </div>
      )}

      {t.status === "analyzing" && (
        <Callout tone="info" title="Reading the template">
          <span className="inline-flex items-center gap-2">
            <ScanText className="size-4 animate-pulse-soft text-info" aria-hidden />
            The AI finds the data the template asks for and where each value goes. It usually takes two to three minutes; this page
            updates by itself.
          </span>
        </Callout>
      )}
      {t.status === "failed" && (
        <Callout
          tone="danger"
          title="The template could not be read reliably"
          action={
            <Button size="sm" onClick={() => run(() => cancel.mutateAsync(undefined), "Template cancelled", () => router.push("/templates"))}>
              Cancel it
            </Button>
          }
        >
          {t.error}
        </Callout>
      )}
      {reviewing && (
        <div className="mb-8">
          <Callout tone="info" title="Check how the template was read">
            Each row is a piece of data the reports will contain: where it appears and where it comes from. Select a field to see it in
            the template on the right, or switch the preview to <strong>A real CV</strong> to see a report this template would write. Nothing
            is used for reports until you confirm it.
          </Callout>
        </div>
      )}

      {t.fields.length > 0 && (
        <div className={cn("grid gap-8", previewOn && wide && "grid-cols-[minmax(0,1fr)_420px]")}>
          <div className="min-w-0 space-y-10">
            {previewOn && !wide && (
              <div className="space-y-3">
                {trialable && <Segmented label="Preview" value={previewOf} options={PREVIEW_OPTIONS} onChange={setPreviewOf} />}
                {previewOf === "cv" && trialable ? (
                  <TemplateTrialPanel templateId={id} height="60vh" />
                ) : (
                  <DocxPreview url={fileUrl(`/templates/${id}/preview`)} highlight={highlight} height="60vh" label="Template filled with field names" />
                )}
              </div>
            )}

            {t.changes && t.status !== "cancelled" && <Changes changes={t.changes} />}

            {t.warnings.length > 0 && (
              <Callout tone="warning" title="Points to check">
                <ul className="list-disc space-y-0.5 pl-4">
                  {t.warnings.map((w) => (
                    <li key={w}>{w}</li>
                  ))}
                </ul>
              </Callout>
            )}

            <Section
              id="fields"
              title="Data the reports will contain"
              description="“If the CV lacks it” decides what happens to that line when a CV does not give the information."
            >
              <div role="table" aria-label="Fields of the template" className="text-small">
                <div role="rowgroup" className="sticky top-14 z-10 hidden border-b bg-canvas md:block">
                  <div role="row" className="grid grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)_11.5rem] gap-4 py-2 text-caption font-semibold text-muted-foreground">
                    <span role="columnheader">Field and where it comes from</span>
                    <span role="columnheader">Where it appears</span>
                    <span role="columnheader">If the CV lacks it</span>
                  </div>
                </div>
                <div role="rowgroup" className="divide-y">
                  {t.fields.map((f) => (
                    <FieldRow
                      key={f.path}
                      field={f}
                      depth={0}
                      editable={reviewing && !setPolicy.isPending}
                      selected={selected}
                      onSelect={previewOn ? setSelected : undefined}
                      onPolicy={(path, policy) => run(() => setPolicy.mutateAsync({ path, policy }), "Rule updated")}
                    />
                  ))}
                </div>
              </div>
            </Section>

            {(t.removed_text.length > 0 || t.notes.length > 0) && (
              <div className="grid gap-10 md:grid-cols-2">
                {t.removed_text.length > 0 && (
                  <Section id="removed" title="Instructions removed from reports" description="Followed when filling the report, then removed.">
                    <ul className="space-y-2 pt-3 text-small">
                      {t.removed_text.map((r) => (
                        <li key={r} className="flex gap-2">
                          <XCircle aria-hidden className="mt-0.5 size-4 shrink-0 text-subtle-foreground" />
                          <span className="text-muted-foreground">{r}</span>
                        </li>
                      ))}
                    </ul>
                  </Section>
                )}
                {t.notes.length > 0 && (
                  <Section id="notes" title="Notes on how it was read" description="Ambiguities and the choice made for each.">
                    <ul className="space-y-2 pt-3 text-small">
                      {t.notes.map((n) => (
                        <li key={n} className="flex gap-2">
                          <Info aria-hidden className="mt-0.5 size-4 shrink-0 text-info" />
                          <span className="text-muted-foreground">{n}</span>
                        </li>
                      ))}
                    </ul>
                  </Section>
                )}
              </div>
            )}
          </div>

          {previewOn && wide && (
            <aside className="min-w-0">
              <div className="sticky top-20">
                <div className="mb-3 flex items-center justify-between gap-3 border-b border-rule pb-1.5">
                  <h2 className="font-serif text-section font-bold text-primary">Preview</h2>
                  {trialable && <Segmented label="Preview" value={previewOf} options={PREVIEW_OPTIONS} onChange={setPreviewOf} />}
                </div>
                {previewOf === "cv" && trialable ? (
                  <TemplateTrialPanel templateId={id} height="calc(100vh - 16rem)" />
                ) : (
                  <>
                    <p className="mb-2 truncate text-caption text-muted-foreground">
                      {selectedField ? `Showing: ${selectedField.label}` : "Each field shows its name. Select a field to find it."}
                    </p>
                    <DocxPreview
                      url={fileUrl(`/templates/${id}/preview`)}
                      highlight={highlight}
                      height="calc(100vh - 12rem)"
                      label="Template filled with field names"
                    />
                  </>
                )}
              </div>
            </aside>
          )}
        </div>
      )}

      {(reviewing || t.status === "analyzing" || (t.status === "confirmed" && !t.is_active)) && (
        <div className="sticky bottom-0 z-20 -mx-4 mt-10 border-t bg-canvas px-4 py-3 sm:-mx-6 sm:px-6 lg:-mx-12 lg:px-12">
          <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-end">
            {(reviewing || t.status === "analyzing") && (
              <Button variant="danger-ghost" className="sm:mr-auto" onClick={onCancel}>
                Cancel template
              </Button>
            )}
            {reviewing && (
              <>
                <Button onClick={() => onConfirm(false)} loading={confirmIt.isPending && confirmIt.variables === false}>
                  <CheckCircle2 /> Confirm as a version
                </Button>
                <Button variant="primary" onClick={() => onConfirm(true)} loading={confirmIt.isPending && confirmIt.variables === true}>
                  <Power /> Confirm and put in use
                </Button>
              </>
            )}
            {t.status === "confirmed" && !t.is_active && (
              <Button variant="primary" loading={activate.isPending} onClick={onActivate}>
                <Power /> Put this version in use
              </Button>
            )}
          </div>
        </div>
      )}

      {t.is_active && (
        <p className="mt-10 text-small text-muted-foreground">
          This version is in use. To change it, upload a new version or put an earlier one back in use from{" "}
          <Link href="/templates" className="font-semibold text-foreground underline underline-offset-4">
            Templates
          </Link>
          .
        </p>
      )}
    </>
  );
}

function findField(fields: FieldReview[], path: string): FieldReview | null {
  for (const f of fields) {
    if (f.path === path) return f;
    const inner = findField(f.fields, path);
    if (inner) return inner;
  }
  return null;
}

function Changes({ changes }: { changes: NonNullable<TemplateDetail["changes"]> }) {
  const none = changes.added.length === 0 && changes.removed.length === 0;
  return (
    <Section
      id="changes"
      title={`Compared with version ${changes.compared_with}, in use`}
      description="Fields are matched by name, so a renamed field shows as one removed and one added."
    >
      {none ? (
        <p className="pt-3 text-small">It asks for the same data as the version in use.</p>
      ) : (
        <div className="grid gap-6 pt-4 sm:grid-cols-2">
          <div>
            <p className="text-small font-semibold text-success">New in this template</p>
            <ul className="mt-2 space-y-1.5 text-small">
              {changes.added.map((a) => (
                <li key={a} className="flex items-center gap-2">
                  <Plus aria-hidden className="size-3.5 text-success" /> {a}
                </li>
              ))}
              {!changes.added.length && <li className="text-muted-foreground">Nothing</li>}
            </ul>
          </div>
          <div>
            <p className="text-small font-semibold text-danger">No longer in the report</p>
            <ul className="mt-2 space-y-1.5 text-small">
              {changes.removed.map((r) => (
                <li key={r} className="flex items-center gap-2">
                  <Minus aria-hidden className="size-3.5 text-danger" /> {r}
                </li>
              ))}
              {!changes.removed.length && <li className="text-muted-foreground">Nothing</li>}
            </ul>
          </div>
        </div>
      )}
    </Section>
  );
}

function FieldRow({
  field: f,
  depth,
  editable,
  selected,
  onSelect,
  onPolicy,
}: {
  field: FieldReview;
  depth: number;
  editable: boolean;
  selected: string | null;
  onSelect?: (path: string) => void;
  onPolicy: (path: string, policy: MissingPolicy) => void;
}) {
  const isList = f.kind === "list";
  const { human, rules } = splitDescription(f.description);
  const isSelected = selected === f.path;
  const canPolicy = depth === 0 && f.source === "cv";
  return (
    <>
      <div
        role="row"
        className={cn(
          "grid gap-x-4 gap-y-2 py-3 md:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)_11.5rem] md:items-start",
          isSelected && "bg-primary-soft/60",
        )}
      >
        <div role="cell" className="min-w-0" style={{ paddingLeft: depth * 20 }}>
          <div className="flex flex-wrap items-center gap-2">
            {onSelect ? (
              <button
                type="button"
                onClick={() => onSelect(f.path)}
                aria-pressed={isSelected}
                className="text-left font-semibold text-foreground underline decoration-border-strong underline-offset-4 hover:text-primary hover:decoration-primary"
              >
                {f.label}
              </button>
            ) : (
              <span className="font-semibold">{f.label}</span>
            )}
            {isList && <Badge>List</Badge>}
          </div>
          <p className="mt-0.5 text-caption font-semibold text-muted-foreground">
            {depth === 0 ? `From ${(SOURCES[f.source] ?? f.source).replace(/^The /, "the ")}` : "From each item of the list"}
          </p>
          {human && <p className="mt-1 text-muted-foreground">{human}</p>}
          {rules && (
            <details className="mt-1 text-caption text-muted-foreground">
              <summary className="cursor-pointer font-semibold hover:text-foreground">How it is read from the CV</summary>
              <p className="mt-1">{rules}</p>
            </details>
          )}
        </div>
        <div role="cell" className="min-w-0 text-muted-foreground">
          <span className="text-caption font-semibold md:hidden">Where it appears: </span>
          {f.appears_in.length ? (
            f.appears_in.map((a) => (
              <p key={a} title={a}>
                <Snippet text={a} />
              </p>
            ))
          ) : (
            <span>—</span>
          )}
        </div>
        <div role="cell">
          {canPolicy &&
            (editable ? (
              <select
                aria-label={`If the CV lacks ${f.label}`}
                value={f.missing}
                onChange={(e) => onPolicy(f.path, e.target.value as MissingPolicy)}
                className="h-8 w-full rounded-md border border-input bg-background px-2 text-small outline-none focus-visible:border-ring"
              >
                <option value="keep_label">{missingText("keep_label", isList)}</option>
                <option value="remove_line">{missingText("remove_line", isList)}</option>
              </select>
            ) : (
              <>
                <span className="text-caption font-semibold text-muted-foreground md:hidden">If the CV lacks it: </span>
                {missingText(f.missing, isList)}
              </>
            ))}
        </div>
      </div>
      {f.fields.map((child) => (
        <FieldRow
          key={child.path}
          field={child}
          depth={depth + 1}
          editable={editable}
          selected={selected}
          onSelect={onSelect}
          onPolicy={onPolicy}
        />
      ))}
    </>
  );
}
