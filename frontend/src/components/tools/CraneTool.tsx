export function CraneTool({ onDone }: { onDone: () => void }) {
  return <button className="btn" onClick={onDone}>Close</button>;
}
