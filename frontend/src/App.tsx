import { useEffect } from "react";
import { BottomPanel } from "./components/BottomPanel";
import { FileDialogs } from "./components/FileDialogs";
import { Dashboard } from "./components/Dashboard";
import { Inspector } from "./components/Inspector";
import { LeftSidebar } from "./components/LeftSidebar";
import { TopBar } from "./components/TopBar";
import { TypicalView } from "./components/TypicalView";
import { MODES, Viewport } from "./components/Viewport";
import { api } from "./lib/api";
import { autosave, startHidden } from "./lib/workflow";
import { projectSettings, useStore } from "./store";
import { removeMembers } from "./lib/draw";
import { removePanels } from "./lib/panels";
import { visibleMembers } from "./lib/select";
import { elementColorKey } from "./three/Members";

export default function App() {
  const { view, error, set } = useStore();
  useEffect(() => {
    api.health().then((ok) => {
      set({ backendOk: ok });
      const st = useStore.getState();
      if (ok && !st.model && !st.busy) st.startGenerator("building", "startup");
      if (!startHidden() && !st.dialog) set({ dialog: "start" });
    });
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") { e.preventDefault(); useStore.getState().saveProject(); return; }
      if (useStore.getState().dialog) { if (e.key === "Escape") set({ dialog: null }); return; }
      const tag = (e.target as HTMLElement).tagName;
      if (tag === "INPUT" || tag === "SELECT" || tag === "TEXTAREA") return;
      const st = useStore.getState();
      const m = MODES.find((x) => x.key === e.key);
      if (m && !e.ctrlKey && !e.metaKey) st.set({ mode: m.id, view: "3d" });
      if (e.key === "F5") { e.preventDefault(); st.analyze(); }
      if (e.key === "F6") { e.preventDefault(); st.runCheckAll(); }
      if (e.key === "Escape") st.set({ selection: null, multi: [], trace: null, boxSelect: false });
      if ((e.key === "b" || e.key === "B") && !e.ctrlKey && !e.metaKey && st.view === "3d") st.set({ boxSelect: !st.boxSelect });
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "a" && st.model && st.view === "3d") {
        e.preventDefault();
        st.selectMembers(visibleMembers(st.model, st.hiddenTypes, st.maxLevel, st.isolated, elementColorKey).map((x) => x.id));
      }
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") { e.preventDefault(); if (e.shiftKey) st.redo(); else st.undo(); }
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "y") { e.preventDefault(); st.redo(); }
      if (e.key === "Delete" && st.multi.length > 1 && !st.selection) {
        const ids = new Set(st.multi);
        if (st.model?.elements.some((x) => ids.has(x.id))) {
          st.editModel((md) => removeMembers(md, ids));
          st.set({ multi: [] });
        }
      }
      if (e.key === "Delete" && (st.selection?.kind === "slab" || st.selection?.kind === "wall")) {
        const id = st.selection.id;
        st.editModel((md) => removePanels(md, [id]));
        st.set({ selection: null });
      }
      if (e.key === "Delete" && st.selection?.kind === "element") {
        const id = st.selection.id;
        st.editModel((md) => removeMembers(md, [id]));
        st.set({ selection: null });
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  // copy of the work in this browser, 2 s after the last change; the start screen offers it after a crash or a closed tab
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined, failed = false;
    const save = () => {
      timer = undefined;
      const st = useStore.getState();
      if (!st.model || st.model === st.pristine) return;
      const ok = autosave(st.model, projectSettings(st));
      if (!ok && !failed) st.set({ log: [...st.log, "[WARNING] Autosave does not work in this browser (storage full or blocked). Save the project with Ctrl+S."] });
      failed = !ok;
    };
    const off = useStore.subscribe((s, p) => {
      if (s.model === p.model) return;
      clearTimeout(timer);
      timer = setTimeout(save, 2000);
    });
    const flush = () => { if (timer) { clearTimeout(timer); save(); } };
    window.addEventListener("pagehide", flush);
    return () => { off(); clearTimeout(timer); window.removeEventListener("pagehide", flush); };
  }, []);
  return (
    <div className="h-full flex flex-col">
      <TopBar />
      {error && (
        <div className="bg-red-500/15 border-b border-red-500/40 text-red-200 text-xs px-3 py-1.5 flex justify-between">
          <span>{error}</span><button onClick={() => set({ error: null })}>✕</button>
        </div>
      )}
      <div className="flex-1 flex min-h-0">
        <LeftSidebar />
        <main className="flex-1 flex flex-col min-w-0">
          {view === "3d" ? <Viewport /> : view === "dashboard" ? <Dashboard /> : <TypicalView />}
          <BottomPanel />
        </main>
        <Inspector />
      </div>
      <FileDialogs />
    </div>
  );
}
