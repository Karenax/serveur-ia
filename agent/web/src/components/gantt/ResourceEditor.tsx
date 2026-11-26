/**
 * Édition des ressources du planning (GAN-F01).
 *
 * Le formulaire couvre les champs de la commande ressource, y compris les taux
 * par profil et les indisponibilités ajoutés au contrat pour cette carte. Une
 * personne du référentiel peut être liée par son identifiant ; une ressource
 * externe reste distincte même à nom égal, car l'identité est la clé.
 */
import { useEffect, useMemo, useRef, useState } from "react";
import type { Absence, AbsenceRessource, ChampsRessource, Ressource } from "../../lib/gantt/types";

type Personne = { cle: string; nom: string; uuid?: string };

type Props = {
  ressources: Ressource[];
  absences?: Absence[];
  personnes?: Personne[];
  canEdit?: boolean;
  canViewCosts?: boolean;
  onValider: (champs: ChampsRessource) => void;
  onFermer: () => void;
};

type Erreur = { champ: string; message: string } | null;

const formatDate = (valeur: string) => (valeur ? valeur.split("-").reverse().join("/") : "");

/** Valeurs par défaut stables : une liste littérale change d'identité à chaque rendu. */
const ABSENCES_VIDES: Absence[] = [];
const PERSONNES_VIDES: Personne[] = [];

export function ResourceEditor({
  ressources,
  absences = ABSENCES_VIDES,
  personnes = PERSONNES_VIDES,
  canEdit = true,
  canViewCosts = true,
  onValider,
  onFermer,
}: Props) {
  const [cle, setCle] = useState("");
  const [nom, setNom] = useState("");
  const [role, setRole] = useState("");
  const [courriel, setCourriel] = useState("");
  const [telephone, setTelephone] = useState("");
  const [actif, setActif] = useState(true);
  const [taux, setTaux] = useState<{ profil: string; valeur: string }[]>([]);
  const [indisponibilites, setIndisponibilites] = useState<AbsenceRessource[]>([]);
  const [personne, setPersonne] = useState("");
  const [erreur, setErreur] = useState<Erreur>(null);
  const [confirmation, setConfirmation] = useState(false);
  const nomRef = useRef<HTMLInputElement | null>(null);

  const choisie = useMemo(() => ressources.find((valeur) => valeur.cle === cle) ?? null, [ressources, cle]);
  const absencesDeLaRessource = useMemo(
    () => absences.filter((valeur) => valeur.ressource === cle),
    [absences, cle],
  );
  /** Signature textuelle : elle ne change que si les dates de la ressource changent. */
  const empreinteAbsences = absencesDeLaRessource
    .map((valeur) => `${valeur.debut}/${valeur.fin}`)
    .join("|");

  useEffect(() => {
    if (!choisie) {
      setNom("");
      setRole("");
      setCourriel("");
      setTelephone("");
      setActif(true);
      setTaux([]);
      setIndisponibilites([]);
      setPersonne("");
      return;
    }
    setNom(choisie.nom);
    setRole(choisie.role ?? "");
    setCourriel(choisie.courriel ?? "");
    setTelephone(choisie.telephone ?? "");
    setActif(choisie.active ?? true);
    setTaux(Object.entries(choisie.taux ?? {}).map(([profil, valeur]) => ({ profil, valeur: String(valeur) })));
    setIndisponibilites(absencesDeLaRessource.map((valeur) => ({ debut: valeur.debut, fin: valeur.fin })));
    setPersonne("");
  }, [choisie, empreinteAbsences]);

  useEffect(() => {
    nomRef.current?.focus();
  }, []);

  function valider(): ChampsRessource | null {
    if (!nom.trim()) {
      setErreur({ champ: "nom", message: "Saisissez le nom de la ressource." });
      nomRef.current?.focus();
      return null;
    }
    const rates: Record<string, number> = {};
    for (const ligne of taux) {
      if (!ligne.profil.trim()) {
        setErreur({ champ: "taux", message: "Chaque taux porte un nom de profil." });
        return null;
      }
      const valeur = Number(ligne.valeur);
      if (!Number.isFinite(valeur) || valeur < 0) {
        setErreur({ champ: "taux", message: "Un taux est un nombre positif." });
        return null;
      }
      rates[ligne.profil.trim()] = valeur;
    }
    for (const absence of indisponibilites) {
      if (!absence.debut || !absence.fin) {
        setErreur({ champ: "absences", message: "Une indisponibilité a un début et une fin." });
        return null;
      }
      if (absence.fin < absence.debut) {
        setErreur({ champ: "absences", message: "Une indisponibilité se termine avant de commencer." });
        return null;
      }
    }
    setErreur(null);
    return {
      action: choisie ? "modifier" : "creer",
      resource_id: choisie?.cle ?? null,
      name: nom.trim(),
      role: role.trim() || null,
      contacts: courriel.trim() || null,
      phone: telephone.trim() || null,
      active: actif,
      rates,
      absences: indisponibilites,
    };
  }

  return (
    <section className="gantt-ressource" aria-label="Ressources du planning">
      <h4>Ressources</h4>
      <p className="gantt-ressource-aide">
        Une ressource externe garde son identité même si son nom ressemble à celui d'une personne
        du référentiel.
      </p>

      <label>
        Ressource
        <select value={cle} onChange={(event) => setCle(event.target.value)}>
          <option value="">Nouvelle ressource</option>
          {ressources.map((valeur) => (
            <option key={valeur.cle} value={valeur.cle}>
              {valeur.nom} · {valeur.cle}
            </option>
          ))}
        </select>
      </label>

      {personnes.length > 0 && (
        <label>
          Personne du référentiel
          <select
            value={personne}
            onChange={(event) => {
              setPersonne(event.target.value);
              const trouvee = personnes.find((valeur) => valeur.cle === event.target.value);
              if (trouvee) setNom(trouvee.nom);
            }}
          >
            <option value="">Ressource externe</option>
            {personnes.map((valeur) => (
              <option key={valeur.cle} value={valeur.cle}>
                {valeur.nom}
                {valeur.uuid ? ` · ${valeur.uuid.slice(0, 8)}` : ""}
              </option>
            ))}
          </select>
        </label>
      )}

      <label>
        Nom
        <input ref={nomRef} value={nom} maxLength={120} onChange={(event) => setNom(event.target.value)} />
      </label>

      <label>
        Rôle
        <input value={role} maxLength={120} onChange={(event) => setRole(event.target.value)} />
      </label>

      <label>
        Courriel
        <input value={courriel} maxLength={255} onChange={(event) => setCourriel(event.target.value)} />
      </label>

      <label>
        Téléphone
        <input value={telephone} maxLength={32} onChange={(event) => setTelephone(event.target.value)} />
      </label>

      {canViewCosts && <fieldset className="gantt-ressource-taux">
        <legend>Taux par profil</legend>
        {taux.map((ligne, index) => (
          <div key={index} className="gantt-ressource-ligne">
            <input
              aria-label={`Profil ${index + 1}`}
              value={ligne.profil}
              placeholder="standard"
              onChange={(event) =>
                setTaux((precedent) =>
                  precedent.map((valeur, rang) => (rang === index ? { ...valeur, profil: event.target.value } : valeur)),
                )
              }
            />
            <input
              aria-label={`Taux ${index + 1}`}
              type="number"
              min={0}
              step="0.01"
              value={ligne.valeur}
              onChange={(event) =>
                setTaux((precedent) =>
                  precedent.map((valeur, rang) => (rang === index ? { ...valeur, valeur: event.target.value } : valeur)),
                )
              }
            />
            <button
              type="button"
              className="button secondary sm"
              aria-label={`Retirer le taux ${index + 1}`}
              onClick={() => setTaux((precedent) => precedent.filter((_, rang) => rang !== index))}
            >
              Retirer
            </button>
          </div>
        ))}
        <button
          type="button"
          className="button secondary sm"
          onClick={() => setTaux((precedent) => [...precedent, { profil: "standard", valeur: "0" }])}
        >
          Ajouter un taux
        </button>
      </fieldset>}

      <fieldset className="gantt-ressource-absences">
        <legend>Indisponibilités</legend>
        {indisponibilites.map((absence, index) => (
          <div key={index} className="gantt-ressource-ligne">
            <input
              aria-label={`Début de l'indisponibilité ${index + 1}`}
              type="date"
              value={absence.debut}
              onChange={(event) =>
                setIndisponibilites((precedent) =>
                  precedent.map((valeur, rang) => (rang === index ? { ...valeur, debut: event.target.value } : valeur)),
                )
              }
            />
            <input
              aria-label={`Fin de l'indisponibilité ${index + 1}`}
              type="date"
              value={absence.fin}
              onChange={(event) =>
                setIndisponibilites((precedent) =>
                  precedent.map((valeur, rang) => (rang === index ? { ...valeur, fin: event.target.value } : valeur)),
                )
              }
            />
            <button
              type="button"
              className="button secondary sm"
              aria-label={`Retirer l'indisponibilité ${index + 1}`}
              onClick={() => setIndisponibilites((precedent) => precedent.filter((_, rang) => rang !== index))}
            >
              Retirer
            </button>
          </div>
        ))}
        <button
          type="button"
          className="button secondary sm"
          onClick={() =>
            setIndisponibilites((precedent) => [...precedent, { debut: "", fin: "" }])
          }
        >
          Ajouter une indisponibilité
        </button>
      </fieldset>

      <label className="gantt-ressource-case">
        <input type="checkbox" checked={actif} onChange={(event) => setActif(event.target.checked)} />
        Ressource active
      </label>
      {!actif && (
        <p className="gantt-ressource-note">
          Archiver conserve les affectations et les indisponibilités ; la ressource n'est plus
          proposée pour de nouvelles affectations.
        </p>
      )}

      {erreur && (
        <p className="gantt-ressource-erreur" role="alert">
          {erreur.message}
        </p>
      )}

      {confirmation ? (
        <div className="gantt-ressource-confirmation" role="alertdialog" aria-label="Confirmer le retrait">
          <p>
            Retirer {choisie?.nom ?? "cette ressource"} ? Les affectations existantes seront
            retirées avec elle.
          </p>
          <div className="gantt-ressource-actions">
            <button
              type="button"
              className="button primary sm"
              disabled={!canEdit}
              onClick={() => {
                if (choisie) onValider({ action: "supprimer", resource_id: choisie.cle });
                setConfirmation(false);
              }}
            >
              Retirer
            </button>
            <button type="button" className="button secondary sm" onClick={() => setConfirmation(false)}>
              Annuler
            </button>
          </div>
        </div>
      ) : (
        <div className="gantt-ressource-actions">
          <button
            type="button"
            className="button primary sm"
            disabled={!canEdit}
            onClick={() => {
              const champs = valider();
              if (champs) onValider(champs);
            }}
          >
            {choisie ? "Enregistrer la ressource" : "Créer la ressource"}
          </button>
          {choisie && (
            <button
              type="button"
              className="button secondary sm"
              disabled={!canEdit}
              onClick={() => setConfirmation(true)}
            >
              Retirer la ressource
            </button>
          )}
          <button type="button" className="button secondary sm" onClick={onFermer}>
            Fermer
          </button>
        </div>
      )}

      {choisie && indisponibilites.length > 0 && (
        <p className="gantt-ressource-note">
          {indisponibilites.length === 1
            ? `1 indisponibilité enregistrée, du ${formatDate(indisponibilites[0].debut)} au ${formatDate(indisponibilites[0].fin)}.`
            : `${indisponibilites.length} indisponibilités enregistrées.`}
        </p>
      )}
    </section>
  );
}
