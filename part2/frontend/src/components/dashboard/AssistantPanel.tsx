import { ChevronDown, Loader2, MessageSquareText, Send } from "lucide-react";
import { useState } from "react";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { ALL, fmtRange } from "@/lib/analytics";
import { answer, type Answer } from "@/lib/insights";
import { useDashboard } from "./dashboard-context";
import { Pill } from "./primitives";

const SUGGESTED = ["How did protein bar perform this week?", "Which stores lost the most organic visibility?", "Which competitor gained share?", "Where did we observe stock problems?"];
type Msg = { role: "user"; text: string } | { role: "assistant"; a: Answer };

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
  const ask = (q: string) => {
    if (!q.trim() || loading) return;
    setMsgs((m) => [...m, { role: "user", text: q }]);
    setInput("");
    setLoading(true);
    setTimeout(() => {
      setMsgs((m) => [...m, { role: "assistant", a: answer(data, scope, q) }]);
      setLoading(false);
    }, 500);
  };
  const scopeText = [fmtRange(data, scope.start, scope.end), scope.city === ALL ? "All cities" : scope.city, scope.storeId === ALL ? "All stores" : data.stores.find((s) => s.id === scope.storeId)?.name, scope.keywordId === ALL ? "All keywords" : data.keywords.find((k) => k.id === scope.keywordId)?.term].join(" · ");
  return (
    <Sheet open={assistantOpen} onOpenChange={setAssistantOpen}>
      <SheetContent className="flex w-full flex-col gap-0 p-0 sm:max-w-md">
        <SheetHeader className="gap-1.5 border-b p-4">
          <SheetTitle className="font-display">Ask your data</SheetTitle>
          <SheetDescription>{scopeText} · {data.run.id}</SheetDescription>
          <Pill tone="warning">Sample mode — answers computed from sample data; AI model not connected</Pill>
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
                <p>{m.a.text}</p>
                {m.a.evidence.length > 0 && (
                  <details className="group mt-2">
                    <summary className="flex cursor-pointer list-none items-center gap-1 text-xs font-medium text-primary">Show calculation evidence <ChevronDown className="size-3 group-open:rotate-180" /></summary>
                    <ul className="mt-1.5 list-disc space-y-0.5 pl-4 text-xs text-muted-foreground">{m.a.evidence.map((e) => <li key={e}>{e}</li>)}</ul>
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
