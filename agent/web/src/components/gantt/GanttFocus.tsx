type Props = {
  actif: boolean;
  onChange: (actif: boolean) => void;
};

export function GanttFocusButton({ actif, onChange }: Props) {
  return (
    <button type="button" className="button secondary sm gantt-focus-button"
      aria-pressed={actif} onClick={() => onChange(!actif)}>
      {actif ? "Quitter le mode Gantt" : "Mode Gantt"}
    </button>
  );
}
