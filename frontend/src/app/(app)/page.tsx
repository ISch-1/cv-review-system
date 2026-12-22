"use client";

import { Briefcase, CircleAlert, CircleCheck, CircleDashed, ChevronRight, Loader, Plus, Upload } from "lucide-react";
import Link from "next/link";
import { useIsManager } from "@/components/app-shell";
import { Callout, EmptyState, PageHeader } from "@/components/ui/blocks";
import { Button } from "@/components/ui/button";
import { Section, Skeleton } from "@/components/ui/primitives";
import { STAGE_LABEL, STAGE_ORDER, attentionReasons, stageOf, type Stage } from "@/lib/attention";
import { usePositions, useQueue, useTemplates } from "@/lib/queries";
import type { PositionSummary } from "@/lib/types";
import { cn, formatEta, formatRelative, plural } from "@/lib/utils";

/** Each group's heading carries its state's colour, so the page reads at a glance. */
const STAGE_ICON: Record<Stage, { icon: typeof CircleAlert; className: string }> = {
  attention: { icon: CircleAlert, className: "text-warning" },
  preparing: { icon: Loader, className: "text-info" },
  open: { icon: CircleDashed, className: "text-primary" },
  ready: { icon: CircleCheck, className: "text-success" },
  empty: { icon: Upload, className: "text-subtle-foreground" },
};

const SHOWN_PER_GROUP: Partial<Record<Stage, number>> = { ready: 6, empty: 6 };

/** The worklist: every position the user can see, grouped by what it needs, most urgent first. */
export default function OverviewPage() {
  const isManager = useIsManager();
  const { data: positions, isPending } = usePositions();
  const { data: queue } = useQueue();
  const { data: templates } = useTemplates(isManager);

  const awaitingReview = templates?.filter((t) => t.status === "review") ?? [];
  const groups = STAGE_ORDER.map((stage) => ({
    stage,
    items: (positions ?? [])
      .filter((p) => stageOf(p) === stage)
      .sort((a, b) => b.updated_at.localeCompare(a.updated_at)),
  })).filter((g) => g.items.length > 0);

  const today = new Date().toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long", year: "numeric" });

  return (
    <>
      <PageHeader
        title="Overview"
        meta={<span>{today}</span>}
        description={positions && positions.length > 0 ? <Summary positions={positions} queueEta={lastEta(queue)} /> : undefined}
        actions={
          <Button variant="primary" asChild>
            <Link href="/positions?new=1">
              <Plus /> New position
            </Link>
          </Button>
        }
      />

      {isManager && awaitingReview.length > 0 && (
        <div className="mb-8">
          <Callout
            tone="warning"
            title={`${plural(awaitingReview.length, "new template")} awaiting your review`}
            action={
              <Button size="sm" asChild>
                <Link href={`/templates/${awaitingReview[0].id}`}>Review</Link>
              </Button>
            }
          >
            A new template is not used for any report until a manager confirms it.
          </Callout>
        </div>
      )}

      {isPending ? (
        <div className="space-y-3" aria-busy>
          <Skeleton className="h-6 w-40" />
          <Skeleton className="h-14" />
          <Skeleton className="h-14" />
          <Skeleton className="h-14" />
        </div>
      ) : groups.length === 0 ? (
        <EmptyState
          icon={Briefcase}
          title="No positions yet"
          description="Create a position with its job title and hiring company, then add the candidates' CVs."
          action={
            <Button variant="primary" asChild>
              <Link href="/positions?new=1">
                <Plus /> New position
              </Link>
            </Button>
          }
        />
      ) : (
        <div className="space-y-10">
          {groups.map(({ stage, items }) => {
            const limit = SHOWN_PER_GROUP[stage] ?? items.length;
            return (
              <Section
                key={stage}
                id={`stage-${stage}`}
                title={
                  <span className="inline-flex items-center gap-2">
                    <StageIcon stage={stage} />
                    {STAGE_LABEL[stage]} · {items.length}
                  </span>
                }
              >
                <ul className="divide-y">
                  {items.slice(0, limit).map((p) => (
                    <WorkItem key={p.id} p={p} stage={stage} />
                  ))}
                </ul>
                {items.length > limit && (
                  <p className="pt-3 text-small">
                    <Link href="/positions" className="font-semibold text-primary underline-offset-4 hover:underline">
                      {items.length - limit} more in Positions
                    </Link>
                  </p>
                )}
              </Section>
            );
          })}
        </div>
      )}
    </>
  );
}

function lastEta(queue: ReturnType<typeof useQueue>["data"]) {
  return Math.max(0, ...(queue?.items.map((i) => i.eta_seconds ?? 0) ?? [0]));
}

function Summary({ positions, queueEta }: { positions: PositionSummary[]; queueEta: number }) {
  const t = positions.reduce(
    (a, p) => ({ ready: a.ready + p.ready, preparing: a.preparing + p.in_progress, attention: a.attention + (attentionReasons(p).length ? 1 : 0) }),
    { ready: 0, preparing: 0, attention: 0 },
  );
  const parts = [plural(positions.length, "position"), `${plural(t.ready, "report")} ready`];
  if (t.preparing) parts.push(`${t.preparing} being prepared${queueEta ? ` (${formatEta(queueEta)})` : ""}`);
  if (t.attention) parts.push(`${plural(t.attention, "position")} needing attention`);
  return <>{parts.join(" · ")}.</>;
}

function WorkItem({ p, stage }: { p: PositionSummary; stage: Stage }) {
  const reasons = attentionReasons(p);
  const status =
    stage === "attention"
      ? reasons.join(" · ")
      : stage === "preparing"
        ? `${p.in_progress} being prepared · ${p.ready} of ${p.candidates} ready`
        : stage === "ready"
          ? `${plural(p.candidates, "report")} ready`
          : stage === "empty"
            ? "No CVs added yet"
            : `${p.ready} of ${p.candidates} reports ready`;
  return (
    <li>
      <Link
        href={`/positions/${p.id}`}
        className="group -mx-3 grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-6 gap-y-0.5 rounded-md px-3 py-3 transition-colors hover:bg-raised md:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)_9rem_1rem]"
      >
        <span className="min-w-0">
          <span className="block truncate font-semibold group-hover:text-primary">{p.job_title}</span>
          <span className="block truncate text-small text-muted-foreground">{p.hiring_company}</span>
        </span>
        <span
          className={cn(
            "col-span-2 row-start-2 text-small md:col-span-1 md:row-start-auto",
            stage === "attention" ? "font-semibold text-warning-foreground" : "text-muted-foreground",
          )}
        >
          {status}
        </span>
        <span className="tabular col-start-2 row-start-1 text-right text-caption text-muted-foreground md:col-start-auto md:row-start-auto">
          Updated {formatRelative(p.updated_at)}
        </span>
        <ChevronRight aria-hidden className="hidden size-4 text-subtle-foreground transition-transform group-hover:translate-x-0.5 md:block" />
      </Link>
    </li>
  );
}

function StageIcon({ stage }: { stage: Stage }) {
  const { icon: Icon, className } = STAGE_ICON[stage];
  return <Icon aria-hidden className={cn("size-[1.05rem] shrink-0", className)} strokeWidth={2.25} />;
}
