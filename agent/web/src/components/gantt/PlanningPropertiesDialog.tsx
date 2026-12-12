import { useId, useLayoutEffect, useRef, useState, type ReactNode } from "react";

type Props = {
  titre: string;
  onFermer: () => void;
  modifier: boolean;
  children: ReactNode;
};

/** Une seule boîte, commune au détail d'un élément et aux paramètres d'un lien. */
export function PlanningPropertiesDialog({ titre, onFermer, modifier, children }: Props) {
  const boite = useRef<HTMLDialogElement>(null);
  const titreId = useId();
  const continuer = useRef<HTMLButtonElement>(null);
  const [confirmation, setConfirmation] = useState(false);

  useLayoutEffect(() => {
    const dialogue = boite.current;
    if (!dialogue) return;
    if (typeof dialogue.showModal === "function") dialogue.showModal();
    else dialogue.setAttribute("open", "");
    return () => { if (typeof dialogue.close === "function") dialogue.close(); };
  }, []);

  useLayoutEffect(() => { if (confirmation) continuer.current?.focus(); }, [confirmation]);

  function demanderFermeture() {
    if (modifier) setConfirmation(true);
    else onFermer();
  }

  return (
    <dialog
      ref={boite}
      className="gantt-properties-dialog"
      aria-modal="true"
      aria-labelledby={titreId}
      onCancel={event => { event.preventDefault(); demanderFermeture(); }}
      onKeyDown={event => {
        if (event.key !== "Escape") return;
        event.preventDefault();
        event.stopPropagation();
        demanderFermeture();
      }}
    >
      <header className="gantt-properties-heading">
        <h3 id={titreId}>{titre}</h3>
        <button type="button" className="button secondary sm" onClick={demanderFermeture}>Fermer</button>
      </header>
      <div className="gantt-properties-content" inert={confirmation || undefined}>{children}</div>
      {confirmation && (
        <div className="gantt-properties-footer" aria-label="Saisie en cours">
          <p role="status">Vos modifications sont en cours de saisie.</p>
          <button ref={continuer} type="button" className="button secondary sm" onClick={() => {
            setConfirmation(false);
            requestAnimationFrame(() => boite.current?.querySelector<HTMLElement>(".gantt-properties-content :is(input, select, button):enabled")?.focus());
          }}>Reprendre la saisie</button>
          <button type="button" className="button secondary sm" onClick={onFermer}>Abandonner la saisie</button>
        </div>
      )}
    </dialog>
  );
}
