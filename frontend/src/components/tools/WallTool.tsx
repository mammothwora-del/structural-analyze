export function WallTool({ onDone }: { onDone: () => void }) {
  return <button className="btn" onClick={onDone}>Close</button>;
}
