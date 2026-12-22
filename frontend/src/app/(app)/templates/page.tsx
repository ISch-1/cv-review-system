"use client";

import { Download, FileStack, FileUp, Lock, MoreHorizontal, Power } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useRef } from "react";
import { toast } from "sonner";
import { useIsManager } from "@/components/app-shell";
import { DocxPreview } from "@/components/docx-preview";
import { TemplateStatusBadge } from "@/components/status";
import { useActivationConfirm } from "@/components/template-activation";
import { Callout, EmptyState, PageHeader } from "@/components/ui/blocks";
import { Button } from "@/components/ui/button";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/overlays";
import { Section, Skeleton, Table, TD, TH, THead, TR } from "@/components/ui/primitives";
import { api, errorMessage, fileUrl, upload } from "@/lib/api-client";
import { useAction, useTemplates } from "@/lib/queries";
import type { Template } from "@/lib/types";
import { formatDate, formatRelative } from "@/lib/utils";

export default function TemplatesPage() {
  const isManager = useIsManager();
  const router = useRouter();
  const { data, isPending } = useTemplates(isManager);
  const input = useRef<HTMLInputElement>(null);
  const send = useAction((f: File) => upload<Template>("/templates", "file", [f]));
  const activate = useAction((t: Template) => api.post<Template>(`/templates/${t.id}/activate`));
  const confirmActivation = useActivationConfirm();

  if (!isManager) {
    return <EmptyState icon={Lock} title="For managers" description="Only managers can change the template the reports use." />;
  }

  const active = data?.find((t) => t.is_active);
  const awaiting = data?.filter((t) => t.status === "review" || t.status === "analyzing") ?? [];

  async function onFile(file: File) {
    if (!file.name.toLowerCase().endsWith(".docx")) {
      toast.error("Upload the template as a Word document (.docx)");
      return;
    }
    try {
      const t = await send.mutateAsync(file);
      router.push(`/templates/${t.id}`);
    } catch (e) {
      toast.error("The template could not be uploaded", { description: errorMessage(e) });
    }
  }

  async function onActivate(t: Template) {
    if (!(await confirmActivation({ templateId: t.id, number: t.number }))) return;
    try {
      await activate.mutateAsync(t);
      toast.success(`Version ${t.number} is now in use`);
    } catch (e) {
      toast.error(errorMessage(e));
    }
  }

  return (
    <>
      <PageHeader
        title="Templates"
        description="Your Word template decides what every report contains and how it looks. When you change it, upload the new version: it is read, you review it, and nothing changes for reports until you put it in use."
        actions={
          <>
            <Button onClick={() => input.current?.click()} loading={send.isPending}>
              <FileUp /> Upload new version
            </Button>
            <input
              ref={input}
              type="file"
              accept=".docx,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
              className="sr-only"
              tabIndex={-1}
              aria-label="New template version (.docx)"
              onChange={(e) => {
                const f = e.target.files?.[0];
                e.target.value = "";
                if (f) onFile(f);
              }}
            />
          </>
        }
      />

      {awaiting.map((t) => (
        <div key={t.id} className="mb-6">
          <Callout
            tone={t.status === "review" ? "warning" : "info"}
            title={t.status === "review" ? `${t.filename} is awaiting your review` : `${t.filename} is being read`}
            action={
              <Button size="sm" asChild>
                <Link href={`/templates/${t.id}`}>{t.status === "review" ? "Review" : "Open"}</Link>
              </Button>
            }
          >
            {t.status === "review"
              ? "Check how it was read, then confirm it. It is not used for reports until then."
              : "This takes two to three minutes. You can review it as soon as it is ready."}
          </Callout>
        </div>
      ))}

      <div className="space-y-10">
        <Section id="in-use" title="In use">
          {isPending ? (
            <Skeleton className="mt-4 h-48" />
          ) : active ? (
            <div className="grid gap-6 pt-4 sm:grid-cols-[220px_minmax(0,1fr)]">
              <DocxPreview url={fileUrl(`/templates/${active.id}/file`)} height="300px" label="First page of the template in use" />
              <div>
                <p className="font-serif text-section font-bold text-primary">Version {active.number}</p>
                <dl className="mt-3 grid grid-cols-[8rem_minmax(0,1fr)] gap-y-1.5 text-small">
                  <dt className="text-muted-foreground">File</dt>
                  <dd className="truncate">{active.filename}</dd>
                  <dt className="text-muted-foreground">In use since</dt>
                  <dd>{formatDate(active.activated_at ?? active.confirmed_at)}</dd>
                  <dt className="text-muted-foreground">Uploaded by</dt>
                  <dd>{active.uploaded_by}</dd>
                </dl>
                <div className="mt-5 flex flex-wrap gap-2">
                  <Button asChild>
                    <Link href={`/templates/${active.id}`}>What it asks for</Link>
                  </Button>
                  <Button variant="ghost" asChild>
                    <a href={fileUrl(`/templates/${active.id}/file`)} download>
                      <Download /> Download original
                    </a>
                  </Button>
                </div>
              </div>
            </div>
          ) : (
            <EmptyState icon={FileStack} title="No template in use" description="Reports cannot be generated until a template is put in use." />
          )}
        </Section>

        <Section id="history" title="All versions" description="Every confirmed version is kept, and any of them can be put back in use.">
          {isPending ? (
            <div className="space-y-2 pt-4">
              <Skeleton className="h-12" />
              <Skeleton className="h-12" />
            </div>
          ) : !data?.length ? (
            <EmptyState icon={FileStack} title="No templates yet" description="Upload your team's Word template to start." />
          ) : (
            <Table>
              <THead>
                <tr>
                  <TH className="w-20">Version</TH>
                  <TH>File</TH>
                  <TH>Status</TH>
                  <TH className="hidden md:table-cell">Uploaded</TH>
                  <TH className="w-0">
                    <span className="sr-only">Actions</span>
                  </TH>
                </tr>
              </THead>
              <tbody>
                {data.map((t) => (
                  <TR key={t.id}>
                    <TD className="tabular font-semibold">{t.number ? `v${t.number}` : "—"}</TD>
                    <TD>
                      <Link href={`/templates/${t.id}`} className="font-semibold hover:text-primary hover:underline">
                        {t.filename}
                      </Link>
                    </TD>
                    <TD>
                      <TemplateStatusBadge status={t.status} active={t.is_active} />
                    </TD>
                    <TD className="hidden text-muted-foreground md:table-cell">
                      {formatRelative(t.uploaded_at)}
                      <p className="text-caption">by {t.uploaded_by}</p>
                    </TD>
                    <TD>
                      <div className="flex items-center justify-end gap-1.5">
                        {t.status === "review" && (
                          <Button size="sm" variant="primary" asChild>
                            <Link href={`/templates/${t.id}`}>Review</Link>
                          </Button>
                        )}
                        {t.status === "confirmed" && !t.is_active && (
                          <Button size="sm" onClick={() => onActivate(t)} loading={activate.isPending && activate.variables?.id === t.id}>
                            <Power /> Put in use
                          </Button>
                        )}
                        <DropdownMenu>
                          <DropdownMenuTrigger asChild>
                            <Button size="icon-sm" variant="ghost" aria-label={`More actions for ${t.filename}`}>
                              <MoreHorizontal />
                            </Button>
                          </DropdownMenuTrigger>
                          <DropdownMenuContent>
                            <DropdownMenuItem onSelect={() => router.push(`/templates/${t.id}`)}>
                              <FileStack /> Open
                            </DropdownMenuItem>
                            <DropdownMenuItem asChild>
                              <a href={fileUrl(`/templates/${t.id}/file`)} download>
                                <Download /> Download original
                              </a>
                            </DropdownMenuItem>
                          </DropdownMenuContent>
                        </DropdownMenu>
                      </div>
                    </TD>
                  </TR>
                ))}
              </tbody>
            </Table>
          )}
        </Section>
      </div>
    </>
  );
}
