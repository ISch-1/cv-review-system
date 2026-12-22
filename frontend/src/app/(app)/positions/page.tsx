"use client";

import { ArrowDownUp, Briefcase, ChevronLeft, ChevronRight, Plus, Search, SearchX } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useMemo, useState } from "react";
import { NewPositionDialog } from "@/components/new-position-dialog";
import { EmptyState, PageHeader } from "@/components/ui/blocks";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuTrigger,
} from "@/components/ui/overlays";
import { Badge, Input, Segmented, Skeleton, Table, TD, TH, THead, TR } from "@/components/ui/primitives";
import { attentionReasons, stageOf } from "@/lib/attention";
import { useMe, usePositions } from "@/lib/queries";
import type { PositionSummary } from "@/lib/types";
import { formatDate, formatRelative, plural } from "@/lib/utils";

const FILTERS = {
  all: { label: "All", test: () => true },
  attention: { label: "Needs attention", test: (p: PositionSummary) => stageOf(p) === "attention" },
  preparing: { label: "Being prepared", test: (p: PositionSummary) => p.in_progress > 0 },
  ready: { label: "Ready to send", test: (p: PositionSummary) => stageOf(p) === "ready" },
} as const;
type Filter = keyof typeof FILTERS;

const SORTS = {
  updated: { label: "Recently updated", cmp: (a: PositionSummary, b: PositionSummary) => b.updated_at.localeCompare(a.updated_at) },
  newest: { label: "Newest first", cmp: (a: PositionSummary, b: PositionSummary) => b.created_at.localeCompare(a.created_at) },
  title: { label: "Job title A–Z", cmp: (a: PositionSummary, b: PositionSummary) => a.job_title.localeCompare(b.job_title) },
  company: { label: "Company A–Z", cmp: (a: PositionSummary, b: PositionSummary) => a.hiring_company.localeCompare(b.hiring_company) },
} as const;
type Sort = keyof typeof SORTS;

const PAGE_SIZE = 20;

export default function PositionsPage() {
  return (
    <Suspense>
      <Positions />
    </Suspense>
  );
}

function Positions() {
  const router = useRouter();
  const params = useSearchParams();
  const { data: me } = useMe();
  const { data, isPending, isError } = usePositions();
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState<Filter>("all");
  const [mine, setMine] = useState(false);
  const [sort, setSort] = useState<Sort>("updated");
  const [page, setPage] = useState(0);
  const newOpen = params.get("new") === "1";
  const setNewOpen = (open: boolean) => router.replace(open ? "/positions?new=1" : "/positions", { scroll: false });

  const searched = useMemo(() => {
    const q = query.trim().toLowerCase();
    return (data ?? [])
      .filter((p) => !q || `${p.job_title} ${p.hiring_company}`.toLowerCase().includes(q))
      .filter((p) => !mine || p.created_by === me?.name);
  }, [data, query, mine, me]);
  const rows = useMemo(() => searched.filter(FILTERS[filter].test).sort(SORTS[sort].cmp), [searched, filter, sort]);
  const pages = Math.max(1, Math.ceil(rows.length / PAGE_SIZE));
  const visible = rows.slice(page * PAGE_SIZE, page * PAGE_SIZE + PAGE_SIZE);
  const resetPage = () => setPage(0);

  return (
    <>
      <PageHeader
        title="Positions"
        description="Each position holds the candidates presented to one hiring company."
        actions={
          <Button variant="primary" onClick={() => setNewOpen(true)}>
            <Plus /> New position
          </Button>
        }
      />
      <NewPositionDialog open={newOpen} onOpenChange={setNewOpen} />

      <div className="mb-4 flex flex-col gap-3 lg:flex-row lg:items-center">
        <div className="relative lg:max-w-xs lg:flex-1">
          <Search aria-hidden className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" />
          <Input
            type="search"
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              resetPage();
            }}
            placeholder="Job title or company"
            aria-label="Search positions"
            className="pl-9"
          />
        </div>
        <Segmented
          label="Show positions"
          value={filter}
          onChange={(f) => {
            setFilter(f);
            resetPage();
          }}
          options={(Object.keys(FILTERS) as Filter[]).map((f) => ({
            value: f,
            label: FILTERS[f].label,
            count: data ? searched.filter(FILTERS[f].test).length : undefined,
          }))}
        />
        <div className="flex items-center gap-3 lg:ml-auto">
          <label className="flex items-center gap-2 text-small font-semibold whitespace-nowrap text-muted-foreground">
            <input
              type="checkbox"
              checked={mine}
              onChange={(e) => {
                setMine(e.target.checked);
                resetPage();
              }}
              className="size-4 accent-[var(--primary)]"
            />
            Only mine
          </label>
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button size="sm" className="h-9">
                <ArrowDownUp /> {SORTS[sort].label}
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent>
              <DropdownMenuLabel>Sort by</DropdownMenuLabel>
              {(Object.keys(SORTS) as Sort[]).map((s) => (
                <DropdownMenuItem key={s} onSelect={() => setSort(s)}>
                  {SORTS[s].label}
                </DropdownMenuItem>
              ))}
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
      </div>

      {isPending ? (
        <div className="space-y-2" aria-busy>
          {[0, 1, 2, 3].map((i) => (
            <Skeleton key={i} className="h-14" />
          ))}
        </div>
      ) : isError ? (
        <EmptyState icon={SearchX} title="Positions could not be loaded" description="Check your connection and reload the page." />
      ) : (data ?? []).length === 0 ? (
        <EmptyState
          icon={Briefcase}
          title="No positions yet"
          description="Create a position with its job title and hiring company, then add the candidates' CVs."
          action={
            <Button variant="primary" onClick={() => setNewOpen(true)}>
              <Plus /> New position
            </Button>
          }
        />
      ) : rows.length === 0 ? (
        <EmptyState icon={SearchX} title="No matching positions" description="Try another search or filter." />
      ) : (
        <>
          <div className="border-t border-rule">
            <Table>
              <THead>
                <tr>
                  <TH>Position</TH>
                  <TH className="hidden md:table-cell">Candidates</TH>
                  <TH>Reports</TH>
                  <TH className="hidden text-right lg:table-cell">Updated</TH>
                </tr>
              </THead>
              <tbody>
                {visible.map((p) => (
                  <TR key={p.id} className="relative hover:bg-raised">
                    <TD>
                      {/* One real link covers the row: Ctrl-click and middle-click open it in a new tab */}
                      <Link
                        href={`/positions/${p.id}`}
                        className="font-semibold text-foreground after:absolute after:inset-0 hover:text-primary"
                      >
                        {p.job_title}
                      </Link>
                      <p className="text-small text-muted-foreground">{p.hiring_company}</p>
                    </TD>
                    <TD className="tabular hidden md:table-cell">{p.candidates}</TD>
                    <TD>
                      <ReportSummary p={p} />
                    </TD>
                    <TD className="hidden text-right text-muted-foreground lg:table-cell">
                      {formatRelative(p.updated_at)}
                      <p className="text-caption">
                        Created {formatDate(p.created_at, false)} by {p.created_by}
                      </p>
                    </TD>
                  </TR>
                ))}
              </tbody>
            </Table>
          </div>
          <div className="flex items-center justify-between border-t pt-3 text-caption text-muted-foreground">
            <span>{plural(rows.length, "position")}</span>
            {pages > 1 && (
              <div className="flex items-center gap-2">
                <Button size="icon-sm" variant="ghost" disabled={page === 0} onClick={() => setPage((x) => x - 1)} aria-label="Previous page">
                  <ChevronLeft />
                </Button>
                <span className="tabular">
                  Page {page + 1} of {pages}
                </span>
                <Button size="icon-sm" variant="ghost" disabled={page + 1 >= pages} onClick={() => setPage((x) => x + 1)} aria-label="Next page">
                  <ChevronRight />
                </Button>
              </div>
            )}
          </div>
        </>
      )}
    </>
  );
}

function ReportSummary({ p }: { p: PositionSummary }) {
  if (!p.candidates) return <span className="text-small text-muted-foreground">No CVs added yet</span>;
  const reasons = attentionReasons(p);
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
      <span className="tabular text-small">
        <span className="font-semibold">{p.ready}</span> of {p.candidates} ready
      </span>
      {p.in_progress > 0 && <Badge tone="info">{p.in_progress} being prepared</Badge>}
      {reasons.map((r) => (
        <Badge key={r} tone="warning">
          {r}
        </Badge>
      ))}
    </div>
  );
}
