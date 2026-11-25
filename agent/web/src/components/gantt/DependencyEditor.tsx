/**
 * Éditeur de dépendance (GAN-E06).
 *
 * Le même formulaire crée, modifie et retire un lien, à la souris comme au
 * clavier. Les quatre types sont nommés en français ; le décalage est signé et
 * borné comme sur le serveur. Un cycle est refusé avant tout appel, en nommant
 * le chemin fautif, et le focus revient sur le champ en cause.
 */
import { useEffect, useMemo, useRef, useState } from "react";
import type { Fermete, Lien, TypeLien } from "../../lib/gantt/types";

export const TYPES_LIEN: { id: TypeLien; libelle: string }[] = [
  { id: 1, libelle: "Début-début" },
  { id: 2, libelle: "Fin-début" },
  { id: 3, libelle: "Fin-fin" },
  { id: 4, libelle: "Début-fin" },
];

const BORNE = 3650;

/** Chemin du cycle créé par `candidat`, ou `null` si le graphe reste acyclique. */
export function detecterCycle(liens: Lien[], candidat: Lien): string[] | null {
  const arcs = new Map<string, string[]>();
  const ajouter = (lien: Lien) => {
    const liste = arcs.get(lien.predecesseur) ?? [];
    liste.push(lien.successeur);
    arcs.set(lien.predecesseur, liste);
  };
  for (const lien of liens) {
    if (lien.predecesseur === candidat.predecesseur && lien.successeur === candidat.successeur) continue;
    ajouter(lien);
  }
  ajouter(candidat);

  const chemin: string[] = [];
  const vus = new Set<string>();
  const chercher = (depuis: string, cible: string): boolean => {
    if (depuis === cible) {
      chemin.push(depuis);
      return true;
    }
    if (vus.has(depuis)) return false;
    vus.add(depuis);
    for (const suivant of arcs.get(depuis) ?? []) {
      if (chercher(suivant, cible)) {
        chemin.unshift(depuis);
        return true;
      }
    }
    return false;
  };
  if (!chercher(candidat.successeur, candidat.predecesseur)) return null;
  return chemin;
}

type TacheNommee = { cle: string; nom: string };

type Props = {
  taches: TacheNommee[];
  liens: Lien[];
  lien?: Lien | null;
  defaut?: { predecesseur?: string | null; successeur?: string | null };
  onValider: (lien: Lien) => void;
  onSupprimer?: (lien: Lien) => void;
  onFermer: () => void;
};

type Erreur = { champ: "predecesseur" | "successeur" | "decalage"; message: string } | null;

export function DependencyEditor({
  taches,
  liens,
  lien = null,
  defaut,
  onValider,
  onSupprimer,
  onFermer,
}: Props) {
  const [predecesseur, setPredecesseur] = useState(lien?.predecesseur ?? defaut?.predecesseur ?? "");
  const [successeur, setSuccesseur] = useState(lien?.successeur ?? defaut?.successeur ?? "");
  const [type, setType] = useState<TypeLien>(lien?.type ?? 2);
  const [decalage, setDecalage] = useState(String(lien?.decalage ?? 0));
  const [fermete, setFermete] = useState<Fermete>(lien?.fermete ?? "forte");
  const [erreur, setErreur] = useState<Erreur>(null);
  const refs = {
    predecesseur: useRef<HTMLSelectElement | null>(null),
    successeur: useRef<HTMLSelectElement | null>(null),
    decalage: useRef<HTMLInputElement | null>(null),
  };

  const titres = useMemo(() => new Map(taches.map((tache) => [tache.cle, tache.nom])), [taches]);

  useEffect(() => {
    if (lien) refs.successeur.current?.focus();
    else refs.predecesseur.current?.focus();
  }, [lien]);

  function soumettre() {
    if (!predecesseur) {
      setErreur({ champ: "predecesseur", message: "Choisissez la tâche qui précède." });
      refs.predecesseur.current?.focus();
      return;
    }
    if (!successeur) {
      setErreur({ champ: "successeur", message: "Choisissez la tâche qui suit." });
      refs.successeur.current?.focus();
      return;
    }
    if (predecesseur === successeur) {
      setErreur({ champ: "successeur", message: "Une tâche ne peut pas dépendre d'elle-même." });
      refs.successeur.current?.focus();
      return;
    }
    const valeur = Number(decalage);
    if (!Number.isInteger(valeur) || Math.abs(valeur) > BORNE) {
      setErreur({
        champ: "decalage",
        message: `Le décalage doit être un nombre entier de jours, entre −${BORNE} et ${BORNE}.`,
      });
      refs.decalage.current?.focus();
      return;
    }
    const candidat: Lien = { predecesseur, successeur, type, decalage: valeur, fermete };
    const cycle = detecterCycle(liens, candidat);
    if (cycle) {
      const depart = titres.get(predecesseur) ?? predecesseur;
      const parcours = cycle.map((cle) => titres.get(cle) ?? cle).join(" → ");
      setErreur({
        champ: "successeur",
        message: `Ce lien créerait un cycle : ${depart} → ${parcours}.`,
      });
      refs.successeur.current?.focus();
      return;
    }
    setErreur(null);
    onValider(candidat);
  }

  return (
    <form
      className="gantt-dependance-editeur"
      noValidate
      aria-label={lien ? "Modifier la dépendance" : "Nouvelle dépendance"}
      onSubmit={(event) => {
        event.preventDefault();
        soumettre();
      }}
      onKeyDown={(event) => {
        if (event.key === "Escape") {
          event.stopPropagation();
          onFermer();
        }
      }}
    >
      <h4>{lien ? "Modifier la dépendance" : "Relier deux tâches"}</h4>

      <label>
        Tâche qui précède
        <select
          ref={refs.predecesseur}
          value={predecesseur}
          aria-invalid={erreur?.champ === "predecesseur" || undefined}
          aria-describedby={erreur?.champ === "predecesseur" ? "gantt-dependance-erreur" : undefined}
          onChange={(event) => setPredecesseur(event.target.value)}
        >
          <option value="">Choisir…</option>
          {taches.map((tache) => (
            <option key={tache.cle} value={tache.cle}>
              {tache.nom}
            </option>
          ))}
        </select>
      </label>

      <label>
        Tâche qui suit
        <select
          ref={refs.successeur}
          value={successeur}
          aria-invalid={erreur?.champ === "successeur" || undefined}
          aria-describedby={erreur?.champ === "successeur" ? "gantt-dependance-erreur" : undefined}
          onChange={(event) => setSuccesseur(event.target.value)}
        >
          <option value="">Choisir…</option>
          {taches.map((tache) => (
            <option key={tache.cle} value={tache.cle}>
              {tache.nom}
            </option>
          ))}
        </select>
      </label>

      <label>
        Type de lien
        <select value={type} onChange={(event) => setType(Number(event.target.value) as TypeLien)}>
          {TYPES_LIEN.map((valeur) => (
            <option key={valeur.id} value={valeur.id}>
              {valeur.libelle}
            </option>
          ))}
        </select>
      </label>

      <label>
        Décalage en jours ouvrés
        <input
          ref={refs.decalage}
          type="number"
          inputMode="numeric"
          step={1}
          min={-BORNE}
          max={BORNE}
          value={decalage}
          aria-invalid={erreur?.champ === "decalage" || undefined}
          aria-describedby={
            erreur?.champ === "decalage"
              ? "gantt-decalage-aide gantt-dependance-erreur"
              : "gantt-decalage-aide"
          }
          onChange={(event) => setDecalage(event.target.value)}
        />
      </label>
      <small id="gantt-decalage-aide">Négatif pour avancer, positif pour retarder.</small>

      <label>
        Fermeté
        <select value={fermete} onChange={(event) => setFermete(event.target.value as Fermete)}>
          <option value="forte">Forte</option>
          <option value="souple">Souple</option>
        </select>
      </label>

      {erreur && (
        <p className="gantt-dependance-erreur" id="gantt-dependance-erreur" role="alert">
          {erreur.message}
        </p>
      )}

      <div className="gantt-dependance-actions">
        <button type="submit" className="button primary sm">
          {lien ? "Enregistrer le lien" : "Créer le lien"}
        </button>
        {lien && onSupprimer && (
          <button type="button" className="button secondary sm" onClick={() => onSupprimer(lien)}>
            Retirer le lien
          </button>
        )}
        <button type="button" className="button secondary sm" onClick={onFermer}>
          Annuler
        </button>
      </div>
    </form>
  );
}
