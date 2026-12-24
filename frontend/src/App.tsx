import { useEffect } from "react";
import { BottomPanel } from "./components/BottomPanel";
import { CommandSearch } from "./components/CommandSearch";
import { Dashboard } from "./components/Dashboard";
import { FileDialogs } from "./components/FileDialogs";
import { Icon } from "./components/icons";
import { Inspector } from "./components/Inspector";
import { LeftPanel } from "./components/LeftPanel";
import { Ribbon } from "./components/Ribbon";
import { TopBar } from "./components/TopBar";
import { TypicalView } from "./components/TypicalView";
import { Notices } from "./components/ui";
import { MODES } from "./components/ViewOverlays";
import { Viewport } from "./components/Viewport";
import { api } from "./lib/api";
import { command, deleteSelected, runCommand } from "./lib/commands";
import { tr } from "./lib/lang";
import { visibleMembers } from "./lib/select";
import { autosave, startHidden } from "./lib/workflow";
import { projectSettings, useStore } from "./store";
import { elementColorKey } from "./three/Members";

export default function App() {
  const { view, error, set, searchOpen } = useStore();
  useEffect(() => {
    api.health().then((ok) => {
      set({ backendOk: ok });
      const st = useStore.getState();
      if (ok && !st.model && !st.busy) st.startGenerator("building", "startup");
      if (!startHidden() && !st.dialog) set({ dialog: "start" });
    });
    const onKey = (e: KeyboardEvent) => {
      const st = useStore.getState(), ctrl = e.ctrlKey || e.metaKey, k = e.key.toLowerCase();
      if (ctrl && k === "s") { e.preventDefault(); st.saveProject(); return; }
      if (ctrl && k === "k") { e.preventDefault(); if (!st.dialog) set({ searchOpen: !st.searchOpen }); return; }
      // F5 never reloads the page (that would lose the results); in a field the value typed is taken first
      if (e.key === "F5" || e.key === "F6") {
        e.preventDefault();
        if (st.dialog || st.searchOpen) return;
        (document.activeElement as HTMLElement | null)?.blur();
        setTimeout(() => { const now = useStore.getState(); if (e.key === "F5") now.analyze(); else now.runCheckAll(); });
        return;
      }
      if (st.searchOpen) return;
      if (ctrl && k === "o") { e.preventDefault(); if (!st.dialog) runCommand(command("open")); return; }
      if (st.dialog) { if (e.key === "Escape") set({ dialog: null }); return; }
      const tag = (e.target as HTMLElement).tagName;
      if (tag === "INPUT" || tag === "SELECT" || tag === "TEXTAREA") return;
      const m = MODES.find((x) => x.key === e.key);
      if (m && !ctrl) st.goMode(m.id);
      if (e.key === "Escape") st.set({ selection: null, multi: [], trace: null, boxSelect: false });
      if (k === "b" && !ctrl && st.view === "3d") st.set({ boxSelect: !st.boxSelect });
      if (ctrl && k === "a" && st.model && st.view === "3d") {
        e.preventDefault();
        st.selectMembers(visibleMembers(st.model, st.hiddenTypes, st.maxLevel, st.isolated, elementColorKey).map((x) => x.id));
      }
      if (ctrl && k === "z") { e.preventDefault(); if (e.shiftKey) st.redo(); else st.undo(); }
      if (ctrl && k === "y") { e.preventDefault(); st.redo(); }
      if (e.key === "Delete") deleteSelected();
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
    <div className="flex h-full flex-col">
      <TopBar />
      <Ribbon />
      {error && (
        <div role="alert" className="flex items-center gap-2 border-b border-red-500/40 bg-red-500/15 px-3 py-1.5 text-[12.5px] text-red-200">
          <Icon name="alert" size={17} /><span className="flex-1">{error}</span>
          <button aria-label={tr("ปิดข้อความ", "Dismiss")} onClick={() => set({ error: null })}><Icon name="close" size={14} /></button>
        </div>
      )}
      <div className="flex min-h-0 flex-1">
        <LeftPanel />
        <main className="relative flex min-w-0 flex-1 flex-col">
          {view === "3d" ? <Viewport /> : view === "dashboard" ? <Dashboard /> : <TypicalView />}
          <Notices />
        </main>
        <Inspector />
      </div>
      <BottomPanel />
      <FileDialogs />
      {searchOpen && <CommandSearch />}
      <input id="open-project" type="file" accept=".sproj,.json" className="hidden" onChange={async (e) => {
        const f = e.target.files?.[0];
        e.target.value = "";                                // the same file can be opened again
        if (!f) return;
        useStore.getState().openProject(await f.text(), f.name);
        if (useStore.getState().dialog === "start") set({ dialog: null });
      }} />
    </div>
  );
}
