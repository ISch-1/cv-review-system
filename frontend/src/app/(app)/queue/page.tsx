"use client";

import { Clock, Inbox, Loader2, RotateCcw, Undo2 } from "lucide-react";
import Link from "next/link";
import { toast } from "sonner";
import { EmptyState, PageHeader, useConfirm } from "@/components/ui/blocks";
import { Button } from "@/components/ui/button";
import { Badge, Section, Skeleton } from "@/components/ui/primitives";
import { api, errorMessage } from "@/lib/api-client";
import { useAction, useQueue } from "@/lib/queries";
import type { QueueItem } from "@/lib/types";
import { formatEta, formatRelative, plural } from "@/lib/utils";

const STATE: Record<QueueItem["state"], { label: string; tone: "info" | "neutral" | "warning"; icon: typeof Clock }> = {
  processing: { label: "Being prepared", tone: "info", icon: Loader2 },
  waiting: { label: "Waiting", tone: "neutral", icon: Clock },
  retrying: { label: "Waiting to retry", tone: "warning", icon: RotateCcw },
};

export default function QueuePage() {
  const { data: q, isPending } = useQueue();

  // Group the user's items by what they belong to: a position, or the templates.
  const groups = new Map<string, { link: string; items: QueueItem[] }>();
  for (const i of q?.items ?? []) {
    const forTemplates = i.kind === "interpret_template" || i.kind === "template_trial";
    const key = forTemplates ? "Templates" : i.context;
    const g = groups.get(key) ?? { link: forTemplates ? "/templates" : i.link, items: [] };
    g.items.push(i);
    groups.set(key, g);
  }
  const hidden = q ? q.total - q.items.length : 0;

  return (
    <>
      <PageHeader
        title="Queue"
        description="CVs and new templates are read one after another, in the order they arrive. The AI service has a fixed capacity per minute, so a large upload waits its turn here."
      />

      {isPending || !q ? (
        <div className="space-y-3" aria-busy>
          <Skeleton className="h-5 w-96" />
          <Skeleton className="h-14" />
          <Skeleton className="h-14" />
        </div>
      ) : q.total === 0 ? (
        <EmptyState icon={Inbox} title="The queue is empty" description="New CVs are read as soon as they are uploaded." />
      ) : (
        <>
          <p className="mb-8 text-body" aria-live="polite">
            <span className="font-semibold">{plural(q.total, "item")}</span> in the queue · it should be clear in{" "}
            {formatEta(q.total * q.seconds_per_item)} · each CV takes about {Math.round(q.seconds_per_item)} seconds.
            {hidden > 0 && (
              <span className="text-muted-foreground"> Colleagues&apos; items ({hidden}) count towards the places but are not shown.</span>
            )}
          </p>
          {groups.size === 0 ? (
            <p className="text-small text-muted-foreground">Nothing of yours is waiting.</p>
          ) : (
            <div className="space-y-10">
              {[...groups.entries()].map(([title, g]) => (
                <Section
                  key={title}
                  title={
                    <Link href={g.link} className="hover:underline">
                      {title}
                    </Link>
                  }
                >
                  <ul className="divide-y" aria-live="polite">
                    {g.items.map((i) => (
                      <QueueRow key={`${i.kind}-${i.id}`} item={i} />
                    ))}
                  </ul>
                </Section>
              ))}
            </div>
          )}
        </>
      )}
    </>
  );
}

function QueueRow({ item: i }: { item: QueueItem }) {
  const confirm = useConfirm();
  const cancel = useAction(() => api.post(`/reports/${i.id}/cancel`));
  const s = STATE[i.state];

  async function onCancel() {
    const ok = await confirm({
      title: `Take ${i.label} out of the queue?`,
      description: "The report is not prepared. If it was the candidate's first report, the candidate and the uploaded CV are removed.",
      confirmLabel: "Take out of the queue",
    });
    if (!ok) return;
    try {
      await cancel.mutateAsync(undefined);
      toast.success(`${i.label} taken out of the queue`);
    } catch (e) {
      toast.error(errorMessage(e));
    }
  }

  return (
    <li className="grid grid-cols-[2.5rem_minmax(0,1fr)_auto] items-center gap-x-4 gap-y-1 py-3 sm:grid-cols-[2.5rem_minmax(0,1fr)_10rem_7rem_auto]">
      <span className="tabular text-small text-muted-foreground" aria-label={`Place ${i.place}`}>
        {i.place}
      </span>
      <div className="min-w-0">
        <p className="truncate font-semibold">{i.label}</p>
        <p className="text-caption text-muted-foreground">Added {formatRelative(i.queued_at)}</p>
        {i.message && <p className="mt-0.5 text-caption text-muted-foreground">{i.message}</p>}
      </div>
      <div className="col-start-2 sm:col-start-auto">
        <Badge tone={s.tone}>
          <s.icon className={i.state === "processing" ? "animate-spin" : undefined} /> {s.label}
        </Badge>
      </div>
      <span className="tabular col-start-3 row-start-1 text-right text-small text-muted-foreground sm:col-start-auto sm:row-start-auto">
        {formatEta(i.eta_seconds)}
      </span>
      <div className="col-start-3 flex justify-end sm:col-start-auto">
        {i.removable && (
          <Button size="sm" variant="ghost" onClick={onCancel} loading={cancel.isPending} aria-label={`Take ${i.label} out of the queue`}>
            <Undo2 /> Remove
          </Button>
        )}
      </div>
    </li>
  );
}
