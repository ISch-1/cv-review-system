"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useRouter } from "next/navigation";
import { useMemo } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";
import { z } from "zod";
import { api, errorMessage } from "@/lib/api-client";
import { useAction, usePositions } from "@/lib/queries";
import type { PositionDetail, PositionSummary } from "@/lib/types";
import { plural } from "@/lib/utils";
import { Callout } from "./ui/blocks";
import { Button } from "./ui/button";
import { Dialog, DialogContent, DialogFooter } from "./ui/overlays";
import { Field, Input } from "./ui/primitives";

const schema = z.object({
  job_title: z.string().trim().min(2, "Enter the job title.").max(300, "Keep it under 300 characters."),
  hiring_company: z.string().trim().min(2, "Enter the hiring company.").max(300, "Keep it under 300 characters."),
  regenerate: z.boolean().optional(),
});
type Values = z.infer<typeof schema>;

/** Companies already used, so a client is picked rather than typed a second way. */
function useCompanies() {
  const { data } = usePositions();
  return useMemo(() => {
    const seen = new Map<string, string>();
    for (const p of data ?? []) {
      const key = p.hiring_company.trim().toLowerCase();
      if (!seen.has(key)) seen.set(key, p.hiring_company);
    }
    return [...seen.values()].sort((a, b) => a.localeCompare(b));
  }, [data]);
}

function PositionForm({
  initial,
  readyReports = 0,
  submitLabel,
  pending,
  error,
  onCancel,
  onSubmit,
}: {
  initial?: PositionSummary;
  readyReports?: number;
  submitLabel: string;
  pending: boolean;
  error: unknown;
  onCancel: () => void;
  onSubmit: (v: Values) => void;
}) {
  const companies = useCompanies();
  const {
    register,
    handleSubmit,
    watch,
    formState: { errors },
  } = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: { job_title: initial?.job_title ?? "", hiring_company: initial?.hiring_company ?? "", regenerate: true },
  });
  const changed =
    !!initial &&
    (watch("job_title")?.trim() !== initial.job_title || watch("hiring_company")?.trim() !== initial.hiring_company);

  return (
    <form onSubmit={handleSubmit(onSubmit)} className="space-y-4" noValidate>
      <Field id="job_title" label="Job title" hint="As it should appear on the reports, e.g. Chief Operating Officer." error={errors.job_title?.message}>
        <Input
          id="job_title"
          autoFocus
          aria-invalid={!!errors.job_title}
          aria-describedby={errors.job_title ? "job_title-error" : "job_title-hint"}
          {...register("job_title")}
        />
      </Field>
      <Field id="hiring_company" label="Hiring company" hint="The company you are recruiting for. Pick it from the list if it is already a client." error={errors.hiring_company?.message}>
        <Input
          id="hiring_company"
          list="known-companies"
          autoComplete="off"
          aria-invalid={!!errors.hiring_company}
          aria-describedby={errors.hiring_company ? "hiring_company-error" : "hiring_company-hint"}
          {...register("hiring_company")}
        />
        <datalist id="known-companies">
          {companies.map((c) => (
            <option key={c} value={c} />
          ))}
        </datalist>
      </Field>
      {initial && readyReports > 0 && changed && (
        <label className="flex items-start gap-2.5 rounded-md border bg-raised px-3 py-2.5 text-small">
          <input type="checkbox" className="mt-1 size-4 accent-[var(--primary)]" {...register("regenerate")} />
          <span>
            Prepare the {plural(readyReports, "ready report")} again with the new details
            <span className="block text-caption text-muted-foreground">
              Reports already made show the old details until they are generated again.
            </span>
          </span>
        </label>
      )}
      {!!error && <Callout tone="danger" title={errorMessage(error)} />}
      <DialogFooter>
        <Button type="button" onClick={onCancel}>
          Cancel
        </Button>
        <Button type="submit" variant="primary" loading={pending}>
          {submitLabel}
        </Button>
      </DialogFooter>
    </form>
  );
}

export function NewPositionDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const router = useRouter();
  const create = useAction((v: Values) =>
    api.post<PositionDetail>("/positions", { job_title: v.job_title, hiring_company: v.hiring_company }),
  );

  async function onSubmit(values: Values) {
    try {
      const p = await create.mutateAsync(values);
      onOpenChange(false);
      router.push(`/positions/${p.id}`);
    } catch {
      /* shown in the form */
    }
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(o) => {
        if (!o) create.reset();
        onOpenChange(o);
      }}
    >
      <DialogContent title="New position" description="Reports name the position and the hiring company. You add the candidates' CVs next.">
        <PositionForm
          submitLabel="Create position"
          pending={create.isPending}
          error={create.error}
          onCancel={() => onOpenChange(false)}
          onSubmit={onSubmit}
        />
      </DialogContent>
    </Dialog>
  );
}

export function EditPositionDialog({
  position,
  open,
  onOpenChange,
}: {
  position: PositionSummary;
  open: boolean;
  onOpenChange: (o: boolean) => void;
}) {
  const update = useAction((v: Values) => api.patch<PositionDetail>(`/positions/${position.id}`, v));

  async function onSubmit(values: Values) {
    const again = !!values.regenerate && position.ready > 0;
    try {
      await update.mutateAsync({ ...values, regenerate: again });
      toast.success("Position details saved", {
        description: again ? `${plural(position.ready, "report")} will be prepared again.` : undefined,
      });
      onOpenChange(false);
    } catch {
      /* shown in the form */
    }
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(o) => {
        if (!o) update.reset();
        onOpenChange(o);
      }}
    >
      <DialogContent title="Edit position details" description="The job title and the hiring company as they appear on the reports.">
        <PositionForm
          initial={position}
          readyReports={position.ready}
          submitLabel="Save details"
          pending={update.isPending}
          error={update.error}
          onCancel={() => onOpenChange(false)}
          onSubmit={onSubmit}
        />
      </DialogContent>
    </Dialog>
  );
}
