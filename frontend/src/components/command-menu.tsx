"use client";

import { Command } from "cmdk";
import { Briefcase, FileStack, FileUp, Inbox, ListOrdered, Plus, UserRound } from "lucide-react";
import { useRouter } from "next/navigation";
import { Dialog as DialogPrimitive } from "radix-ui";
import { useEffect, useState } from "react";
import { useCandidateSearch, usePositions, useTemplates } from "@/lib/queries";
import type { ReportStatus, User } from "@/lib/types";

const STATUS: Record<ReportStatus, string> = {
  queued: "Waiting",
  processing: "Being prepared",
  ready: "Ready",
  needs_attention: "Needs attention",
  failed: "Failed",
};

/** "Lucía" and "lucia" match the same way the server matches them. */
const fold = (s: string) => s.normalize("NFKD").replace(/\p{M}/gu, "").toLowerCase();

const group =
  "[&_[cmdk-group-heading]]:px-2.5 [&_[cmdk-group-heading]]:py-1.5 [&_[cmdk-group-heading]]:text-caption [&_[cmdk-group-heading]]:text-muted-foreground";
const item =
  "flex h-9 cursor-default items-center gap-2.5 rounded-md px-2.5 text-small outline-none data-[selected=true]:bg-muted [&_svg]:size-4 [&_svg]:shrink-0 [&_svg]:text-muted-foreground";

/**
 * Ctrl/⌘+K, the same everywhere: find a candidate, a position or a template version, go to a
 * page, or start something new. Candidates are looked up on the server, across every position
 * the user can see; the rest is filtered in the browser.
 */
export function CommandMenu({
  open,
  onOpenChange,
  user,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  user: User;
}) {
  const router = useRouter();
  const isManager = user.role === "manager";
  const [search, setSearch] = useState("");
  const [term, setTerm] = useState("");
  useEffect(() => {
    const t = setTimeout(() => setTerm(search), 200);
    return () => clearTimeout(t);
  }, [search]);

  const { data: positions } = usePositions();
  const { data: templates } = useTemplates(open && isManager);
  const { data: candidates, isPlaceholderData } = useCandidateSearch(term, open);
  // Only results for what is typed now: never the previous search's while the next one loads.
  const hits = term === search && search.trim().length >= 2 && !isPlaceholderData ? candidates : undefined;

  const go = (href: string) => {
    onOpenChange(false);
    setSearch("");
    router.push(href);
  };

  return (
    <DialogPrimitive.Root
      open={open}
      onOpenChange={(next) => {
        onOpenChange(next);
        if (!next) setSearch("");
      }}
    >
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay className="fixed inset-0 z-50 bg-[oklch(0.2_0.02_265/0.3)] data-[state=open]:animate-in" />
        <DialogPrimitive.Content className="fixed top-[18vh] left-1/2 z-50 w-[calc(100%-2rem)] max-w-xl -translate-x-1/2 overflow-hidden rounded-lg border bg-background shadow-lg data-[state=open]:animate-in">
          <DialogPrimitive.Title className="sr-only">Search or go to</DialogPrimitive.Title>
          <DialogPrimitive.Description className="sr-only">
            Find a candidate, a position{isManager ? ", a template version" : ""} or a page
          </DialogPrimitive.Description>
          <Command label="Search or go to">
            <Command.Input
              value={search}
              onValueChange={setSearch}
              placeholder={isManager ? "Search candidates, positions, templates or pages…" : "Search candidates, positions or pages…"}
              className="h-12 w-full border-b bg-transparent px-4 text-body outline-none placeholder:text-muted-foreground"
            />
            <Command.List className="max-h-96 overflow-y-auto p-2">
              <Command.Empty className="py-8 text-center text-small text-muted-foreground">No results.</Command.Empty>

              {!!hits?.length && (
                <Command.Group heading="Candidates" className={group}>
                  {hits.map((c) => (
                    <Command.Item
                      key={c.id}
                      value={`${c.name} ${fold(c.name)} ${c.position_title} ${c.hiring_company} candidate-${c.id}`}
                      className={item}
                      onSelect={() => go(`/candidates/${c.id}`)}
                    >
                      <UserRound />
                      <span className="truncate font-semibold">{c.name}</span>
                      <span className="truncate text-caption text-muted-foreground">
                        {c.position_title} · {c.hiring_company}
                      </span>
                      {c.status && <span className="ml-auto shrink-0 text-caption text-muted-foreground">{STATUS[c.status]}</span>}
                    </Command.Item>
                  ))}
                </Command.Group>
              )}

              {!!positions?.length && (
                <Command.Group heading="Positions" className={group}>
                  {positions.map((p) => (
                    <Command.Item
                      key={p.id}
                      value={`${p.job_title} ${p.hiring_company} position-${p.id}`}
                      className={item}
                      onSelect={() => go(`/positions/${p.id}`)}
                    >
                      <Briefcase />
                      <span className="truncate">{p.job_title}</span>
                      <span className="ml-auto truncate text-caption text-muted-foreground">{p.hiring_company}</span>
                    </Command.Item>
                  ))}
                </Command.Group>
              )}

              {isManager && !!templates?.length && (
                <Command.Group heading="Templates" className={group}>
                  {templates.map((t) => (
                    <Command.Item
                      key={t.id}
                      value={`template ${t.number ? `version ${t.number}` : "in review"} ${t.filename} template-${t.id}`}
                      className={item}
                      onSelect={() => go(`/templates/${t.id}`)}
                    >
                      <FileStack />
                      <span className="truncate">{t.number ? `Template version ${t.number}` : "Template in review"}</span>
                      <span className="truncate text-caption text-muted-foreground">{t.filename}</span>
                      {t.is_active && <span className="ml-auto shrink-0 text-caption text-muted-foreground">In use</span>}
                    </Command.Item>
                  ))}
                </Command.Group>
              )}

              <Command.Group heading="Actions" className={group}>
                <Command.Item className={item} onSelect={() => go("/positions?new=1")}>
                  <Plus /> New position
                </Command.Item>
                {isManager && (
                  <Command.Item className={item} value="upload a new template" onSelect={() => go("/templates")}>
                    <FileUp /> Upload a new template
                  </Command.Item>
                )}
              </Command.Group>

              <Command.Group heading="Go to" className={group}>
                <Command.Item className={item} onSelect={() => go("/")}>
                  <Inbox /> Overview
                </Command.Item>
                <Command.Item className={item} onSelect={() => go("/positions")}>
                  <Briefcase /> Positions
                </Command.Item>
                <Command.Item className={item} onSelect={() => go("/queue")}>
                  <ListOrdered /> Queue
                </Command.Item>
                {isManager && (
                  <Command.Item className={item} onSelect={() => go("/templates")}>
                    <FileStack /> Templates
                  </Command.Item>
                )}
              </Command.Group>
            </Command.List>
          </Command>
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}
