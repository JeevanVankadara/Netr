import { ChevronDown, Loader2, MessageSquareText, Send } from "lucide-react";
import { useState } from "react";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { ALL, fmtRange } from "@/lib/analytics";
import type { Answer } from "@/lib/insights";
import { useDashboard } from "./dashboard-context";
import { Pill } from "./primitives";

type AssistantAnswer = Answer & { verified?: boolean; unverified?: string[] };

const SUGGESTED = ["How did protein bar perform this week?", "Which stores lost the most organic visibility?", "Which competitor gained share?", "Where did we observe stock problems?"];
type Msg = { role: "user"; text: string } | { role: "assistant"; a: AssistantAnswer };

function AnswerText({ text }: { text: string }) {
  const blocks: { kind: "text" | "list"; lines: string[] }[] = [];
  // Some replies place every bullet on the same line after the introduction.
  const lines = text.replace(/(:)[ \t]+-[ \t]+([^\r\n]+)/g, (_, colon: string, items: string) => {
    const entries = items.split(/[ \t]+-[ \t]+/);
    return entries.length > 1 ? colon + "\n- " + entries.join("\n- ") : colon + " - " + items;
  });
  for (const line of lines.split(/\r?\n/)) {
    const item = line.trim().match(/^[-*•]\s+(.+)$/);
    if (item?.[1]) {
      const last = blocks.at(-1);
      if (last?.kind === "list") last.lines.push(item[1]);
      else blocks.push({ kind: "list", lines: [item[1]] });
    } else if (line.trim()) {
      blocks.push({ kind: "text", lines: [line.trim()] });
    }
  }
  return (
    <div className="space-y-2 [overflow-wrap:anywhere]">
      {blocks.map((block, index) =>
        block.kind === "list" ? (
          <ul key={index} className="list-disc space-y-1 pl-5">
            {block.lines.map((line, itemIndex) => <li key={itemIndex}>{line}</li>)}
          </ul>
        ) : (
          <p key={index}>{block.lines[0]}</p>
        ),
      )}
    </div>
  );
}

export function AssistantButton() {
  const { setAssistantOpen } = useDashboard();
  return (
    <button onClick={() => setAssistantOpen(true)} className="fixed right-5 bottom-5 z-40 inline-flex items-center gap-2 rounded-full bg-primary px-5 py-3 text-sm font-semibold text-primary-foreground shadow-(--shadow-float) hover:opacity-90 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring">
      <MessageSquareText className="size-4" /> Ask your data
    </button>
  );
}

export function AssistantPanel() {
  const { data, scope, assistantOpen, setAssistantOpen } = useDashboard();
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const ask = async (q: string) => {
    if (!q.trim() || loading) return;
    setMsgs((m) => [...m, { role: "user", text: q }]);
    setInput("");
    setLoading(true);
    try {
      const response = await fetch("/api/assistant", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: q, history: msgs.slice(-6).map((m) => (m.role === "user" ? { role: "user", text: m.text } : { role: "assistant", text: m.a.text })), scope: {
          run_id: Number(data.run.id), start_date: data.dates[scope.start], end_date: data.dates[scope.end],
          city: scope.city === ALL ? null : scope.city, store_id: scope.storeId === ALL ? null : scope.storeId,
          keyword: scope.keywordId === ALL ? null : scope.keywordId,
        } }),
      });
      const a: AssistantAnswer = await response.json();
      setMsgs((m) => [...m, { role: "assistant", a }]);
    } catch {
      setMsgs((m) => [...m, { role: "assistant", a: { text: "Could not reach the assistant. Please try again.", evidence: [] } }]);
    } finally {
      setLoading(false);
    }
  };
  const scopeText = [fmtRange(data, scope.start, scope.end), scope.city === ALL ? "All cities" : scope.city, scope.storeId === ALL ? "All stores" : data.stores.find((s) => s.id === scope.storeId)?.name, scope.keywordId === ALL ? "All keywords" : data.keywords.find((k) => k.id === scope.keywordId)?.term].join(" · ");
  return (
    <Sheet open={assistantOpen} onOpenChange={setAssistantOpen}>
      <SheetContent className="flex w-full flex-col gap-0 p-0 sm:max-w-md">
        <SheetHeader className="gap-1.5 border-b p-4">
          <SheetTitle className="font-display">Ask your data</SheetTitle>
          <SheetDescription>{scopeText} · {data.run.id}</SheetDescription>
        </SheetHeader>
        <div className="flex-1 space-y-4 overflow-y-auto p-4" aria-live="polite">
          {msgs.length === 0 && (
            <div className="space-y-2">
              <p className="text-sm text-muted-foreground">Try one of these:</p>
              {SUGGESTED.map((s) => (
                <button key={s} onClick={() => ask(s)} className="block w-full rounded-lg border p-3 text-left text-sm hover:bg-muted">{s}</button>
              ))}
            </div>
          )}
          {msgs.map((m, i) =>
            m.role === "user" ? (
              <p key={i} className="ml-auto max-w-[85%] rounded-2xl rounded-br-sm bg-primary px-3.5 py-2 text-sm text-primary-foreground">{m.text}</p>
            ) : (
              <div key={i} className="max-w-[92%] rounded-2xl rounded-bl-sm bg-muted px-3.5 py-2.5 text-sm">
                <AnswerText text={m.a.text} />
                {m.a.verified === false && (
                  <div className="mt-2"><Pill tone="warning">Unchecked numbers: {(m.a.unverified ?? []).join(", ")} — not found in the data; verify before using</Pill></div>
                )}
                {m.a.evidence.length > 0 && (
                  <details className="group mt-2">
                    <summary className="flex cursor-pointer list-none items-center gap-1 text-xs font-medium text-primary">
                      {m.a.verified ? "Numbers checked against the data · " : ""}Show calculation evidence <ChevronDown className="size-3 group-open:rotate-180" />
                    </summary>
                    <div className="mt-1.5 space-y-2">
                      {m.a.evidence.map((e, j) => (
                        <pre key={j} className="max-h-48 overflow-auto whitespace-pre-wrap rounded bg-background p-2 text-[11px] text-muted-foreground">{e}</pre>
                      ))}
                    </div>
                  </details>
                )}
              </div>
            ),
          )}
          {loading && <p className="flex items-center gap-2 text-sm text-muted-foreground"><Loader2 className="size-4 animate-spin" /> Calculating…</p>}
        </div>
        <form onSubmit={(e) => { e.preventDefault(); ask(input); }} className="flex gap-2 border-t p-3">
          <label htmlFor="ask" className="sr-only">Ask a question</label>
          <input id="ask" value={input} onChange={(e) => setInput(e.target.value)} placeholder="Ask in plain English…" className="h-10 flex-1 rounded-lg border bg-background px-3 text-sm focus-visible:outline-2 focus-visible:outline-ring" />
          <button type="submit" aria-label="Send" disabled={loading} className="grid size-10 place-items-center rounded-lg bg-primary text-primary-foreground disabled:opacity-50"><Send className="size-4" /></button>
        </form>
      </SheetContent>
    </Sheet>
  );
}
