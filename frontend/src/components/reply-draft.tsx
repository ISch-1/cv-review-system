"use client";

import { Check, Copy, Mail, MailPlus } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import type { ReplyDraft } from "@/lib/types";
import { Button } from "./ui/button";
import { Dialog, DialogContent, DialogFooter, DialogTrigger } from "./ui/overlays";

const field =
  "w-full rounded-md border border-input bg-background px-3 text-small outline-none transition-colors focus-visible:border-ring focus-visible:ring-2 focus-visible:ring-ring/20";

/**
 * A short message asking the person for their CV, written from what their document said. It is
 * a draft: the reviewer edits it, then copies it or opens it in their own e-mail program. The
 * app never sends it.
 */
export function ReplyDraftButton({
  draft,
  candidate,
  size = "sm",
}: {
  draft: ReplyDraft;
  candidate: string;
  size?: "sm" | "md";
}) {
  const [open, setOpen] = useState(false);
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button size={size}>
          <MailPlus /> Draft a reply
        </Button>
      </DialogTrigger>
      {open && <ReplyDialog draft={draft} candidate={candidate} />}
    </Dialog>
  );
}

function ReplyDialog({ draft, candidate }: { draft: ReplyDraft; candidate: string }) {
  const [to, setTo] = useState(draft.to ?? "");
  const [subject, setSubject] = useState(draft.subject);
  const [body, setBody] = useState(draft.body);
  const [copied, setCopied] = useState(false);

  async function copy() {
    try {
      await navigator.clipboard.writeText(`Subject: ${subject}\n\n${body}`);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      toast.error("Copying is blocked in this browser; select the text and copy it instead.");
    }
  }

  const mailto = `mailto:${encodeURIComponent(to)}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body)}`;

  return (
    <DialogContent
      title={`Reply to ${candidate}`}
      description="Written from what the document says. Check it and edit it before you send it from your own e-mail."
      className="max-w-xl"
    >
      <div className="space-y-3">
        <label className="block">
          <span className="text-caption font-semibold text-muted-foreground">To</span>
          <input
            type="email"
            value={to}
            onChange={(e) => setTo(e.target.value)}
            placeholder="The document gave no e-mail address"
            className={`${field} mt-1 h-9`}
          />
        </label>
        <label className="block">
          <span className="text-caption font-semibold text-muted-foreground">Subject</span>
          <input value={subject} onChange={(e) => setSubject(e.target.value)} className={`${field} mt-1 h-9`} />
        </label>
        <label className="block">
          <span className="text-caption font-semibold text-muted-foreground">Message</span>
          <textarea
            value={body}
            onChange={(e) => setBody(e.target.value)}
            rows={12}
            className={`${field} mt-1 resize-y py-2 leading-relaxed`}
          />
        </label>
      </div>
      <DialogFooter>
        <Button onClick={copy}>
          {copied ? <Check /> : <Copy />} {copied ? "Copied" : "Copy"}
        </Button>
        <Button variant="primary" asChild>
          <a href={mailto}>
            <Mail /> Open in e-mail
          </a>
        </Button>
      </DialogFooter>
    </DialogContent>
  );
}
