import { cn } from "@/lib/utils";

/** The wordmark: a letter-spaced serif over a fine rule. White over brass on the navigation. */
export function Logo({ compact, onDark, className }: { compact?: boolean; onDark?: boolean; className?: string }) {
  return (
    <span className={cn("inline-flex flex-col items-start leading-none", className)}>
      <span className={cn("font-serif text-[1.0625rem] font-bold tracking-[0.2em]", onDark ? "text-sidebar-foreground" : "text-primary")}>
        CV REVIEW
      </span>
      {!compact && (
        <>
          <span aria-hidden className={cn("mt-1.5 h-px w-full", onDark ? "bg-brass" : "bg-rule")} />
          <span className={cn("letterspaced mt-1.5 text-[0.625rem] font-semibold", onDark ? "text-sidebar-muted" : "text-muted-foreground")}>
            From CV to report
          </span>
        </>
      )}
    </span>
  );
}

/** The initials of the wordmark, for the folded navigation. */
export function Monogram({ className }: { className?: string }) {
  return (
    <span className={cn("inline-flex w-8 flex-col items-center leading-none", className)} aria-hidden>
      <span className="font-serif text-[1.25rem] font-bold text-sidebar-foreground">CV</span>
      <span className="mt-1 h-px w-full bg-brass" />
    </span>
  );
}
