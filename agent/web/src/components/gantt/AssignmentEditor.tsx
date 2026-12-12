/**
 * Édition des affectations d'une tâche (GAN-F02).
 *
 * Une tâche porte plusieurs personnes, chacune avec sa charge, son rôle sur la
 * tâche et un marqueur de coordination. Le composant ne calcule rien : il décrit
 * la charge cumulée qu'il connaît et produit les opérations `affectation` que
 * l'espace de travail fait simuler avant application.
 */
import { useEffect, useMemo, useRef, useState } from "react";
import type { Affectation, Operation, Ressource } from "../../lib/gantt/types";

type Tache = { cle: string; nom: string; responsable?: string | null };

type Props = {
  tache: Tache;
  affectations: Affectation[];
  ressources: Ressource[];
  canEdit?: boolean;
  onOperations: (operations: Operation[], message: string) => void;
  onFermer: () => void;
  libelleFermeture?: string;
};

const formatCharge = (valeur: number) =>
  Number.isInteger(valeur) ? `${valeur} %` : `${valeur.toFixed(1).replace(".", ",")} %`;

export function AssignmentEditor({
  tache,
  affectations,
  ressources,
  canEdit = true,
  onOperations,
  onFermer,
  libelleFermeture = "Fermer",
}: Props) {
  const surLaTache = useMemo(
    () => affectations.filter((valeur) => valeur.tache === tache.cle),
    [affectations, tache.cle],
  );
  const nomDe = (cle: string) =>
    ressources.find((valeur) => valeur.cle === cle)?.nom ?? cle;
  const responsableTache = tache.responsable ? nomDe(tache.responsable) : null;

  const [modifiee, setModifiee] = useState<string | null>(null);
  const [ressource, setRessource] = useState("");
  const [charge, setCharge] = useState("100");
  const [role, setRole] = useState("");
  const [coordination, setCoordination] = useState(false);
  const [erreur, setErreur] = useState("");
  const [retrait, setRetrait] = useState<string | null>(null);
  const ressourceRef = useRef<HTMLSelectElement | null>(null);
  const chargeRef = useRef<HTMLInputElement | null>(null);

  const disponibles = useMemo(
    () => ressources.filter((valeur) => !surLaTache.some((ligne) => ligne.ressource === valeur.cle)),
    [ressources, surLaTache],
  );

  useEffect(() => {
    if (surLaTache.length === 0) {
      setModifiee(null);
      setRessource("");
      setCharge("100");
      setRole("");
      setCoordination(false);
    }
  }, [surLaTache.length]);

  const total = surLaTache.reduce((somme, valeur) => somme + valeur.charge, 0);

  function choisir(valeur: string) {
    if (!valeur) {
      setModifiee(null);
      setRessource("");
      setCharge("100");
      setRole("");
      setCoordination(false);
      return;
    }
    const ligne = surLaTache.find((item) => item.ressource === valeur);
    if (!ligne) return;
    setModifiee(valeur);
    setRessource(valeur);
    setCharge(String(ligne.charge));
    setRole(ligne.role ?? "");
    setCoordination(ligne.responsable);
  }

  function enregistrer() {
    const cible = modifiee ?? ressource;
    if (!cible) {
      setErreur("Choisissez la personne à affecter.");
      ressourceRef.current?.focus();
      return;
    }
    const valeur = Number(charge.replace(",", "."));
    if (!Number.isFinite(valeur) || valeur < 0 || valeur > 1000) {
      setErreur("La charge est un pourcentage entre 0 et 1000.");
      chargeRef.current?.focus();
      return;
    }
    setErreur("");
    const operations: Operation[] = [];
    const autre = surLaTache.find(
      (ligne) => ligne.responsable && ligne.ressource !== cible,
    );
    if (coordination && autre) {
      operations.push({
        type: "affectation",
        valeurs: {
          action: "modifier",
          task_id: tache.cle,
          resource_id: autre.ressource,
          load_percent: autre.charge,
          role: autre.role,
          responsible: false,
        },
      });
    }
    operations.push({
      type: "affectation",
      valeurs: {
        action: modifiee ? "modifier" : "creer",
        task_id: tache.cle,
        resource_id: cible,
        load_percent: valeur,
        role: role.trim() || null,
        responsible: coordination,
      },
    });
    const nom = nomDe(cible);
    onOperations(
      operations,
      modifiee
        ? `Affectation de ${nom} modifiée : ${formatCharge(valeur)}${coordination ? ", coordination" : ""}.`
        : `${nom} affectée à ${formatCharge(valeur)}${coordination ? ", coordination" : ""}.`,
    );
    if (!modifiee) {
      setRessource("");
      setCharge("100");
      setRole("");
      setCoordination(false);
    }
  }

  function retirer() {
    if (!retrait) return;
    const nom = nomDe(retrait);
    onOperations(
      [{ type: "affectation", valeurs: { action: "supprimer", task_id: tache.cle, resource_id: retrait } }],
      `Retrait de ${nom} : le changement reste dans l'historique de la révision.`,
    );
    setRetrait(null);
    if (modifiee === retrait) {
      setModifiee(null);
      setRessource("");
      setCharge("100");
      setRole("");
      setCoordination(false);
    }
  }

  return (
    <section className="gantt-affectation" aria-label={`Affectations de ${tache.nom}`}>
      <h4>Affectations</h4>
      <p className="gantt-affectation-aide">
        Une tâche peut porter plusieurs personnes. La charge cumulée est une somme
        d'effort déclaré, pas une durée.
      </p>

      {surLaTache.length === 0 ? (
        <p className="gantt-affectation-vide">Aucune personne affectée à cette tâche.</p>
      ) : (
        <ul className="gantt-affectation-liste">
          {surLaTache.map((ligne) => (
            <li key={ligne.ressource} className="gantt-affectation-item">
              <span className="gantt-affectation-nom">{nomDe(ligne.ressource)}</span>
              <span className="gantt-affectation-charge">{formatCharge(ligne.charge)}</span>
              {ligne.role && <span className="gantt-affectation-role">{ligne.role}</span>}
              {ligne.responsable && <span className="gantt-affectation-marque">Coordination</span>}
              {retrait === ligne.ressource ? (
                <span className="gantt-affectation-confirmation" role="alertdialog" aria-label={`Retirer ${nomDe(ligne.ressource)}`}>
                  <span>Retirer cette affectation ?</span>
                  <button type="button" className="button primary sm" disabled={!canEdit} onClick={retirer}>
                    Retirer
                  </button>
                  <button type="button" className="button secondary sm" onClick={() => setRetrait(null)}>
                    Annuler
                  </button>
                </span>
              ) : (
                <span className="gantt-affectation-gestes">
                  <button
                    type="button"
                    className="button secondary sm"
                    disabled={!canEdit}
                    aria-label={`Modifier l'affectation de ${nomDe(ligne.ressource)}`}
                    onClick={() => choisir(ligne.ressource)}
                  >
                    Modifier
                  </button>
                  <button
                    type="button"
                    className="button secondary sm"
                    disabled={!canEdit}
                    aria-label={`Retirer l'affectation de ${nomDe(ligne.ressource)}`}
                    onClick={() => setRetrait(ligne.ressource)}
                  >
                    Retirer
                  </button>
                </span>
              )}
            </li>
          ))}
        </ul>
      )}

      <p className="gantt-affectation-total">
        Charge cumulée : <strong>{formatCharge(total)}</strong>
        {total > 100
          ? " — au-delà de 100 %, la tâche porte plus d'effort qu'une personne à temps plein."
          : surLaTache.length > 0
            ? " — dans la limite d'une personne à temps plein."
            : ""}
      </p>

      {responsableTache && (
        <p className="gantt-affectation-note">
          Responsable de la tâche : {responsableTache}. Ce champ se règle dans la fiche de la
          tâche ; la coordination ci-dessous désigne qui suit l'affectation au quotidien.
        </p>
      )}

      {modifiee ? (
        <p className="gantt-affectation-cible">
          Affectation de <strong>{nomDe(modifiee)}</strong>
        </p>
      ) : (
        <label>
          Personne à affecter
          <select
            ref={ressourceRef}
            value={ressource}
            disabled={!canEdit}
            onChange={(event) => setRessource(event.target.value)}
          >
            <option value="">Choisir une personne</option>
            {disponibles.map((valeur) => (
              <option key={valeur.cle} value={valeur.cle}>
                {valeur.nom}
              </option>
            ))}
          </select>
        </label>
      )}

      <label>
        Charge en pourcentage
        <input
          ref={chargeRef}
          type="number"
          min={0}
          max={1000}
          step="1"
          value={charge}
          onChange={(event) => setCharge(event.target.value)}
        />
      </label>

      <label>
        Rôle sur la tâche
        <input value={role} maxLength={120} onChange={(event) => setRole(event.target.value)} />
      </label>

      <label className="gantt-affectation-case">
        <input
          type="checkbox"
          checked={coordination}
          onChange={(event) => setCoordination(event.target.checked)}
        />
        Coordination de l'affectation
      </label>

      {erreur && (
        <p className="gantt-affectation-erreur" role="alert">
          {erreur}
        </p>
      )}

      <div className="gantt-affectation-actions">
        <button type="button" className="button primary sm" disabled={!canEdit} onClick={enregistrer}>
          {modifiee ? "Enregistrer l'affectation" : "Affecter"}
        </button>
        {modifiee && (
          <button type="button" className="button secondary sm" onClick={() => choisir("")}>
            Nouvelle affectation
          </button>
        )}
        <button type="button" className="button secondary sm" onClick={onFermer}>
          {libelleFermeture}
        </button>
      </div>
    </section>
  );
}
