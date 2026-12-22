import { Check } from "lucide-react";
import type { TemplateStatus } from "@/lib/types";
import { cn } from "@/lib/utils";

const STEPS = [
  { key: "upload", label: "Uploaded", hint: "The .docx as your team writes it" },
  { key: "analyze", label: "Read", hint: "The AI finds the data it asks for" },
  { key: "review", label: "Reviewed", hint: "A manager checks the reading" },
  { key: "confirm", label: "Confirmed", hint: "Kept as a numbered version" },
  { key: "active", label: "In use", hint: "New reports use it" },
];

function reached(status: TemplateStatus, active: boolean) {
  if (active) return 5;
  if (status === "confirmed") return 4;
  if (status === "review") return 2;
  if (status === "analyzing") return 1;
  return 1;
}

/** Where a template is in its life: upload → analysis → review → confirmed → in use. */
export function TemplateSteps({ status, active }: { status: TemplateStatus; active: boolean }) {
  const done = reached(status, active);
  const failed = status === "failed" || status === "cancelled";
  return (
    <ol className="grid gap-3 sm:grid-cols-5" aria-label="Template progress">
      {STEPS.map((s, i) => {
        const complete = i < done && !(failed && i >= 1);
        const current = i === done && !failed;
        return (
          <li key={s.key} className="flex gap-2.5 sm:flex-col sm:gap-2" aria-current={current ? "step" : undefined}>
            <div className="flex items-center gap-2 sm:w-full">
              <span
                className={cn(
                  "grid size-6 shrink-0 place-items-center rounded-full border text-[11px] font-semibold",
                  complete && "border-primary bg-primary text-primary-foreground",
                  current && "border-primary text-primary",
                  !complete && !current && "border-border-strong text-muted-foreground",
                )}
              >
                {complete ? <Check className="size-3.5" /> : i + 1}
              </span>
              {i < STEPS.length - 1 && <span className={cn("hidden h-px flex-1 sm:block", complete ? "bg-primary" : "bg-border")} />}
            </div>
            <div>
              <p className={cn("text-small font-semibold", !complete && !current && "text-muted-foreground")}>{s.label}</p>
              <p className="text-caption text-muted-foreground">{s.hint}</p>
            </div>
          </li>
        );
      })}
    </ol>
  );
}
