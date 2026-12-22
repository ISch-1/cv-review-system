"use client";

import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { CheckCircle2, CircleAlert, FileText, FileUp, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { useQueryClient } from "@tanstack/react-query";
import { errorMessage, upload } from "@/lib/api-client";
import type { UploadResult } from "@/lib/types";
import { cn, formatBytes, plural } from "@/lib/utils";
import { Button } from "./ui/button";
import { Badge } from "./ui/primitives";

const MAX_BYTES = 10 * 1024 * 1024;

/** What the file pickers offer: CVs come as PDF or as Word (.docx). */
export const CV_ACCEPT =
  ".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document";

/** Why a file cannot be a CV, judged by its name; the server checks the content. */
export function cvFileProblem(file: File): string | undefined {
  const name = file.name.toLowerCase();
  if (name.endsWith(".pdf") || name.endsWith(".docx") || file.type === "application/pdf") return undefined;
  if (name.endsWith(".doc")) return "Old Word format (.doc): save it as .docx or PDF";
  return "Not a PDF or Word (.docx) file";
}
const MAX_FILES = 30;

interface Staged {
  key: string;
  file: File;
  problem?: string; // blocks this file
  warning?: string; // does not block
}

function validate(file: File, staged: Staged[], existing: string[]): Pick<Staged, "problem" | "warning"> {
  const problem = cvFileProblem(file);
  if (problem) return { problem };
  if (file.size > MAX_BYTES) return { problem: "Larger than 10 MB" };
  if (file.size === 0) return { problem: "Empty file" };
  if (staged.some((s) => s.file.name === file.name && s.file.size === file.size)) return { problem: "Already in this list" };
  if (existing.includes(file.name)) return { warning: "A candidate already has a CV with this name" };
  return {};
}

/**
 * Two steps: choose and check the files (nothing is sent yet), then upload them in one
 * request with real byte progress. Each file is accepted or rejected on its own.
 */
export function CvUploader({
  positionId,
  existingFilenames,
  incoming,
  onUploaded,
}: {
  positionId: number;
  existingFilenames: string[];
  /** Files dropped elsewhere on the page; `at` changes for every drop. */
  incoming?: { files: File[]; at: number } | null;
  onUploaded?: () => void;
}) {
  const qc = useQueryClient();
  const reduce = useReducedMotion();
  const input = useRef<HTMLInputElement>(null);
  const [staged, setStaged] = useState<Staged[]>([]);
  const [over, setOver] = useState(false);
  const [progress, setProgress] = useState<number | null>(null);
  const [results, setResults] = useState<UploadResult[] | null>(null);

  function add(files: FileList | File[]) {
    setResults(null);
    setStaged((current) => {
      const next = [...current];
      for (const file of Array.from(files)) {
        next.push({ key: `${file.name}-${file.size}-${file.lastModified}-${Math.random()}`, file, ...validate(file, next, existingFilenames) });
      }
      return next;
    });
  }

  useEffect(() => {
    if (incoming?.files.length) add(incoming.files);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- only a new drop adds files
  }, [incoming?.at]);

  const valid = staged.filter((s) => !s.problem);
  const tooMany = valid.length > MAX_FILES;
  const uploading = progress !== null;

  async function submit() {
    if (!valid.length || tooMany) return;
    setProgress(0);
    try {
      const res = await upload<UploadResult[]>(`/positions/${positionId}/candidates`, "files", valid.map((s) => s.file), setProgress);
      const added = res.filter((r) => r.candidate_id).length;
      setResults(res);
      setStaged([]);
      if (added) {
        toast.success(`${plural(added, "CV")} added to the processing queue`, {
          description: "Reports are generated one after another; you can leave this page.",
        });
      }
      if (res.some((r) => r.error)) toast.error(`${plural(res.filter((r) => r.error).length, "file")} could not be added`);
      await qc.invalidateQueries();
      const repeated = res.filter((r) => r.duplicate_of);
      if (repeated.length) toast.info(`${plural(repeated.length, "file")} had already been uploaded and ${repeated.length === 1 ? "was" : "were"} not added again`);
      if (added && !res.some((r) => r.error || r.duplicate_of)) onUploaded?.(); // anything unusual stays visible
    } catch (e) {
      toast.error("Upload failed", { description: errorMessage(e) });
    } finally {
      setProgress(null);
    }
  }

  return (
    <div className="space-y-3">
      <div
        role="button"
        tabIndex={0}
        aria-label="Add CV files: drop PDF or Word files here or press Enter to choose files"
        aria-disabled={uploading}
        onClick={() => !uploading && input.current?.click()}
        onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && !uploading && (e.preventDefault(), input.current?.click())}
        onDragOver={(e) => {
          e.preventDefault();
          setOver(true);
        }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => {
          e.preventDefault();
          setOver(false);
          if (!uploading && e.dataTransfer.files.length) add(e.dataTransfer.files);
        }}
        className={cn(
          "group flex cursor-pointer items-center gap-4 rounded-lg border border-dashed px-5 py-6 transition-colors",
          over ? "border-primary bg-primary-soft" : "border-border-strong bg-background hover:border-primary/50 hover:bg-primary-soft/40",
          uploading && "pointer-events-none opacity-60",
        )}
      >
        <FileUp aria-hidden className="size-6 shrink-0 text-primary transition-transform group-hover:-translate-y-0.5" />
        <div className="min-w-0">
          <p className="font-semibold">
            Drop CVs here, or <span className="text-primary underline underline-offset-4">choose files</span>
          </p>
          <p className="text-caption text-muted-foreground">
            PDF or Word (.docx) · up to 10 MB each · up to {MAX_FILES} per upload. Each CV becomes a new candidate.
          </p>
        </div>
        <input
          ref={input}
          type="file"
          accept={CV_ACCEPT}
          multiple
          className="sr-only"
          tabIndex={-1}
          onChange={(e) => {
            if (e.target.files?.length) add(e.target.files);
            e.target.value = "";
          }}
        />
      </div>

      {staged.length > 0 && (
        <div className="rounded-lg border bg-background">
          <div className="flex items-center justify-between border-b px-4 py-2.5">
            <p className="text-small font-semibold">
              {plural(valid.length, "CV")} ready to upload
              {staged.length > valid.length && (
                <span className="font-normal text-muted-foreground"> · {staged.length - valid.length} will be skipped</span>
              )}
            </p>
            <Button variant="ghost" size="sm" onClick={() => setStaged([])} disabled={uploading}>
              Clear
            </Button>
          </div>
          <ul className="max-h-72 divide-y overflow-y-auto" aria-label="Files to upload">
            <AnimatePresence initial={false}>
              {staged.map((s) => (
                <motion.li
                  key={s.key}
                  layout={!reduce}
                  initial={reduce ? false : { opacity: 0, height: 0 }}
                  animate={{ opacity: 1, height: "auto" }}
                  exit={reduce ? undefined : { opacity: 0, height: 0 }}
                  transition={{ duration: 0.15 }}
                  className="flex items-center gap-3 px-4 py-2.5"
                >
                  <FileText aria-hidden className={cn("size-4 shrink-0", s.problem ? "text-subtle-foreground" : "text-primary")} />
                  <div className="min-w-0 flex-1">
                    <p className={cn("truncate text-small", s.problem && "text-muted-foreground line-through")}>{s.file.name}</p>
                    <p className="tabular text-caption text-muted-foreground">{formatBytes(s.file.size)}</p>
                  </div>
                  {s.problem && (
                    <Badge tone="danger">
                      <CircleAlert /> {s.problem}
                    </Badge>
                  )}
                  {s.warning && (
                    <Badge tone="warning" title={s.warning}>
                      <CircleAlert /> Possible duplicate
                    </Badge>
                  )}
                  <Button
                    variant="ghost"
                    size="icon-sm"
                    aria-label={`Remove ${s.file.name}`}
                    disabled={uploading}
                    onClick={() => setStaged((list) => list.filter((x) => x.key !== s.key))}
                  >
                    <X />
                  </Button>
                </motion.li>
              ))}
            </AnimatePresence>
          </ul>
          <div className="flex flex-col gap-3 border-t px-4 py-3 sm:flex-row sm:items-center">
            {uploading ? (
              <div className="flex-1" aria-live="polite">
                <div className="h-1.5 overflow-hidden rounded-full bg-muted" role="progressbar" aria-valuenow={Math.round((progress ?? 0) * 100)} aria-valuemin={0} aria-valuemax={100} aria-label="Upload progress">
                  <div className="h-full rounded-full bg-primary transition-[width] duration-200" style={{ width: `${(progress ?? 0) * 100}%` }} />
                </div>
                <p className="tabular mt-1 text-caption text-muted-foreground">
                  {progress !== null && progress < 1 ? `Uploading… ${Math.round(progress * 100)}%` : "Checking the files…"}
                </p>
              </div>
            ) : (
              <p className="flex-1 text-caption text-muted-foreground">
                {tooMany ? `Upload at most ${MAX_FILES} CVs at a time.` : "Nothing is sent until you upload. You can remove files first."}
              </p>
            )}
            <Button variant="primary" onClick={submit} disabled={!valid.length || tooMany} loading={uploading}>
              Upload {plural(valid.length, "CV")}
            </Button>
          </div>
        </div>
      )}

      {results && (
        <div className="rounded-lg border bg-background" aria-live="polite">
          <p className="border-b px-4 py-2.5 text-small font-semibold">Last upload</p>
          <ul className="divide-y">
            {results.map((r) => (
              <li key={r.filename} className="flex items-center gap-3 px-4 py-2 text-small">
                {r.error ? (
                  <CircleAlert className="size-4 shrink-0 text-danger" aria-label="Not added" />
                ) : r.duplicate_of ? (
                  <CircleAlert className="size-4 shrink-0 text-warning" aria-label="Not added again" />
                ) : (
                  <CheckCircle2 className="size-4 shrink-0 text-success" aria-label="Added" />
                )}
                <span className="min-w-0 flex-1 truncate">{r.filename}</span>
                <span className={cn("text-caption", r.error ? "text-danger" : "text-muted-foreground")}>
                  {r.error ?? (r.duplicate_of ? `Already uploaded, as ${r.duplicate_of}; not added again` : "Added; the report is being prepared")}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
