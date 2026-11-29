import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { defaultScope, type Scope } from "@/lib/analytics";
import type { DrawerTarget } from "@/lib/insights";
import { type SampleData } from "@/lib/sample-data";

type Ctx = {
  data: SampleData;
  scope: Scope;
  setScope: (s: Scope) => void;
  reset: () => void;
  drawer: DrawerTarget;
  openDrawer: (t: DrawerTarget) => void;
  assistantOpen: boolean;
  setAssistantOpen: (o: boolean) => void;
};
const DashboardCtx = createContext<Ctx | null>(null);

export function DashboardProvider({ children }: { children: ReactNode }) {
  const [data, setData] = useState<SampleData | null>(null);
  const [message, setMessage] = useState("Loading collection…");
  useEffect(() => {
    const controller = new AbortController();
    fetch("/api/dashboard", { signal: controller.signal })
      .then(response => {
        if (!response.ok) throw new Error("Collection unavailable");
        return response.json() as Promise<SampleData | null>;
      })
      .then(result => {
        if (controller.signal.aborted) return;
        setData(result);
        if (!result) setMessage("No collection available yet.");
      })
      .catch(() => { if (!controller.signal.aborted) setMessage("Could not load the collection."); });
    return () => controller.abort();
  }, []);
  if (!data) return <main className="p-8" role="status">{message} <button onClick={() => location.reload()}>Reload</button></main>;
  return <LoadedDashboard data={data}>{children}</LoadedDashboard>;
}

function LoadedDashboard({ children, data }: { children: ReactNode; data: SampleData }) {
  const [scope, setScope] = useState<Scope>(() => defaultScope(data.dates.length));
  const [drawer, openDrawer] = useState<DrawerTarget>(null);
  const [assistantOpen, setAssistantOpen] = useState(false);

  const value = useMemo<Ctx>(
    () => ({
      data,
      scope,
      setScope,
      reset: () => setScope(defaultScope(data.dates.length)),
      drawer,
      openDrawer,
      assistantOpen,
      setAssistantOpen,
    }),
    [data, scope, drawer, assistantOpen],
  );
  return <DashboardCtx.Provider value={value}>{children}</DashboardCtx.Provider>;
}

export function useDashboard() {
  const c = useContext(DashboardCtx);
  if (!c) throw new Error("useDashboard must be used inside DashboardProvider");
  return c;
}
