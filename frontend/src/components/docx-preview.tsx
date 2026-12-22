"use client";

import { FileWarning } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { cn } from "@/lib/utils";
import { EmptyState } from "./ui/blocks";
import { Skeleton } from "./ui/primitives";

/** Text to mark in the preview; with `after`/`before`, only between those two pieces of text
 * (used to stay inside one section of the template when field names repeat across sections). */
export interface Highlight {
  text: string;
  after?: string | null;
  before?: string | null;
}

const SAFE_PROTOCOLS = new Set(["http:", "https:", "mailto:", "tel:", "blob:"]);

function safeUrl(value: string) {
  try {
    const url = new URL(value, window.location.href); // also catches "java\tscript:" and the like
    return SAFE_PROTOCOLS.has(url.protocol) || (url.protocol === "data:" && /^\s*data:image\//i.test(value));
  } catch {
    return false;
  }
}

/**
 * A Word file can come from anyone (a candidate's CV), and the preview copies its links as they
 * are: a "javascript:" link would run here, as the signed-in user. Only web, e-mail and phone
 * links stay, they open in a new tab, and no element keeps an event handler.
 */
function neutralise(root: HTMLElement) {
  for (const el of Array.from(root.querySelectorAll("*"))) {
    for (const attr of Array.from(el.attributes)) {
      const name = attr.name.toLowerCase();
      if (name.startsWith("on")) el.removeAttribute(attr.name);
      else if ((name === "href" || name === "xlink:href" || name === "src" || name === "action") && !safeUrl(attr.value)) {
        el.removeAttribute(attr.name);
      }
    }
    if (el.tagName === "A" && el.getAttribute("href") && !el.getAttribute("href")!.startsWith("#")) {
      el.setAttribute("target", "_blank");
      el.setAttribute("rel", "noopener noreferrer");
    }
  }
}

/**
 * Renders a .docx in the page, from the same file that is downloaded. `highlight` marks where a
 * piece of text appears (the template review uses it to show where a field lands).
 */
export function DocxPreview({
  url,
  highlight,
  height = "78vh",
  label = "Document preview",
  className,
}: {
  url: string;
  highlight?: Highlight | null;
  height?: string;
  label?: string;
  className?: string;
}) {
  const container = useRef<HTMLDivElement>(null);
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");

  useEffect(() => {
    let cancelled = false;
    setState("loading");
    (async () => {
      try {
        const [{ renderAsync }, res] = await Promise.all([import("docx-preview"), fetch(url, { credentials: "same-origin" })]);
        if (!res.ok) throw new Error(String(res.status));
        const blob = await res.blob();
        if (cancelled || !container.current) return;
        // Drawn off the page first, so nothing in the document is live before it is checked.
        const staging = document.createElement("div");
        await renderAsync(blob, staging, undefined, {
          inWrapper: true,
          ignoreLastRenderedPageBreak: true,
          renderHeaders: true,
          renderFooters: true,
        });
        neutralise(staging);
        if (cancelled || !container.current) return;
        container.current.replaceChildren(...Array.from(staging.childNodes));
        setState("ready");
      } catch {
        if (!cancelled) setState("error");
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [url]);

  // Scale the A4 pages down to the available width, so the whole page is always visible.
  useEffect(() => {
    const el = container.current;
    if (!el || state !== "ready") return;
    const fit = () => {
      const wrapper = el.querySelector<HTMLElement>(".docx-wrapper");
      const page = wrapper?.querySelector<HTMLElement>("section.docx");
      if (!wrapper || !page) return;
      wrapper.style.zoom = "1";
      const scale = Math.min(1, (el.clientWidth - 8) / (page.offsetWidth + 40));
      wrapper.style.zoom = String(scale);
    };
    fit();
    const observer = new ResizeObserver(fit);
    observer.observe(el);
    return () => observer.disconnect();
  }, [state]);

  useEffect(() => {
    const el = container.current;
    if (!el || state !== "ready") return;
    for (const mark of el.querySelectorAll("mark.field-highlight")) mark.replaceWith(...mark.childNodes);
    el.normalize();
    if (!highlight) return;
    const text = highlight.text.toLowerCase();
    const after = highlight.after?.toLowerCase();
    const before = highlight.before?.toLowerCase();
    const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    const hits: Text[] = [];
    let inside = !after;
    while (walker.nextNode()) {
      const node = walker.currentNode as Text;
      const data = node.data.toLowerCase();
      if (!inside && after && data.includes(after)) inside = true;
      else if (inside && before && data.includes(before)) break;
      if (inside && data.includes(text)) hits.push(node);
    }
    let first: HTMLElement | null = null;
    for (const node of hits) {
      const start = node.data.toLowerCase().indexOf(text);
      const match = node.splitText(start);
      match.splitText(text.length);
      const mark = document.createElement("mark");
      mark.className = "field-highlight";
      match.replaceWith(mark);
      mark.appendChild(match);
      first ??= mark;
    }
    if (first) {
      const box = el.getBoundingClientRect();
      const at = first.getBoundingClientRect();
      el.scrollTo({ top: el.scrollTop + at.top - box.top - box.height / 3, behavior: "smooth" });
    }
  }, [highlight?.text, highlight?.after, highlight?.before, state]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div className={cn("overflow-hidden rounded-lg border bg-muted", className)} role="region" aria-label={label}>
      {state === "loading" && (
        <div className="mx-auto my-5 max-w-[560px] space-y-3 bg-background p-10 shadow-sm" aria-label="Preparing the preview">
          <Skeleton className="h-4 w-1/3" />
          <Skeleton className="h-8 w-2/3" />
          <Skeleton className="h-4 w-1/2" />
          <Skeleton className="mt-8 h-40" />
        </div>
      )}
      {state === "error" && (
        <EmptyState icon={FileWarning} title="The preview could not be shown" description="Download the file to open it in Word." />
      )}
      <div ref={container} className="overflow-auto" style={{ maxHeight: height }} />
    </div>
  );
}
