/**
 * Édition métier d'une tâche (GAN-E07).
 *
 * Le formulaire couvre exactement les champs que les commandes du contrat B06
 * acceptent : titre, durée, début, contrainte, priorité et responsable. Le
 * formulaire transmet aussi l’avancement au moteur. Les notes et les styles
 * passent par les autres vues de Kiara.
 *
 * Les jalons projet ne se créent plus depuis le diagramme : le type jalon et la
 * conversion ne sont proposés que pour un planning local autonome.
 */
import { useEffect, useRef, useState } from "react";
import type { Priorite, Tache } from "../../lib/gantt/types";

export type ChampsTache = {
  title: string;
  duration_days: number;
  /** Type retenu à la création (tâche, jalon ou groupe récapitulatif). */
  type?: Tache["type"];
  progress?: number;
  start_date: string | null;
  constraint_code: number | null;
  constraint_date: string | null;
  priority: Priorite;
  responsible_id: string | null;
};

export type IntentionTache = "creer" | "modifier" | "dupliquer" | "jalon";

type Personne = { cle: string; nom: string };

type Props = {
  tache?: Tache | null;
  /** Type prérempli à la création, choisi depuis le menu « Ajouter ». */
  typeInitial?: Tache["type"];
  parent?: Personne | null;
  responsables?: Personne[];
  onValider: (champs: ChampsTache, intention: IntentionTache) => void;
  onFermer: () => void;
  modeDialogue?: boolean;
  jalonMetier?: boolean;
  datesJalon?: { previsionnelle: string | null; contractuelle: string | null; reelle: string | null };
  onBrouillon?: () => void;
  initial?: ChampsTache;
  lectureSeule?: boolean;
  /** Faux pour un projet : les jalons se gèrent depuis les échéances du projet. */
  autoriserJalons?: boolean;
};

type Erreurs = Partial<Record<"title" | "duration_days" | "progress" | "start_date" | "constraint", string>>;

const PRIORITES: { id: Priorite; libelle: string }[] = [
  { id: "basse", libelle: "Basse" },
  { id: "normale", libelle: "Normale" },
  { id: "haute", libelle: "Haute" },
  { id: "urgente", libelle: "Urgente" },
];

const CONTRAINTES = [
  { code: "", libelle: "Aucune" },
  { code: "1", libelle: "Date imposée" },
  { code: "0", libelle: "Début au plus tôt" },
  { code: "2", libelle: "Fin au plus tard" },
  { code: "3", libelle: "Début au plus tard" },
];

const dateFr = (valeur: string) => valeur.split("-").reverse().join("/");

const dateValide = (valeur: string) => {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(valeur)) return false;
  const temps = Date.parse(`${valeur}T00:00:00Z`);
  return Number.isFinite(temps) && new Date(temps).toISOString().slice(0, 10) === valeur;
};

/** Valide un jeu de champs et rend les erreurs, sans effet de bord. */
export function validerTache(champs: ChampsTache): Erreurs {
  const erreurs: Erreurs = {};
  const titre = champs.title.trim();
  if (!titre) erreurs.title = "Saisissez un titre.";
  else if (titre.length > 255) erreurs.title = "Le titre dépasse 255 caractères.";
  if (!Number.isInteger(champs.duration_days) || champs.duration_days < 0 || champs.duration_days > 10_000) {
    erreurs.duration_days = "La durée doit être un nombre entier de jours ouvrés, de 0 à 10 000.";
  }
  if (champs.progress !== undefined && (!Number.isInteger(champs.progress) || champs.progress < 0 || champs.progress > 100)) {
    erreurs.progress = "Saisissez un avancement entre 0 et 100 %.";
  }
  if (champs.start_date && !dateValide(champs.start_date)) {
    erreurs.start_date = "La date de début doit être une date valide.";
  }
  if (champs.constraint_code !== null) {
    const avecDate = !!champs.constraint_date;
    if (avecDate && !dateValide(champs.constraint_date as string)) {
      erreurs.constraint = "La date de contrainte doit être une date valide.";
    } else if (!avecDate) {
      erreurs.constraint = "Une contrainte exige une date.";
    }
  } else if (champs.constraint_date) {
    erreurs.constraint = "Choisissez le type de contrainte qui porte cette date.";
  }
  return erreurs;
}

export function TaskEditor({
  tache = null,
  typeInitial = "tache",
  parent = null,
  responsables = [],
  onValider,
  onFermer,
  lectureSeule = false,
  modeDialogue = false,
  jalonMetier = false,
  datesJalon,
  onBrouillon,
  initial,
  autoriserJalons = true,
}: Props) {
  const [title, setTitle] = useState(initial?.title ?? tache?.nom ?? "");
  const [duree, setDuree] = useState(String(initial?.duration_days ?? tache?.duree ?? 1));
  const [debut, setDebut] = useState(initial ? initial.start_date ?? "" : (datesJalon ? datesJalon.previsionnelle ?? "" : tache?.debut ?? ""));
  const [progression, setProgression] = useState(String(initial?.progress ?? tache?.avancement ?? 0));
  const [code, setCode] = useState(initial ? initial.constraint_code === null ? "" : String(initial.constraint_code) : tache?.contrainte ? String(tache.contrainte.code) : "");
  const [dateContrainte, setDateContrainte] = useState(initial ? initial.constraint_date ?? "" : tache?.contrainte?.date ?? "");
  const [priorite, setPriorite] = useState<Priorite>(((initial?.priority ?? tache?.priorite) as Priorite) ?? "normale");
  const [responsable, setResponsable] = useState(initial ? initial.responsible_id ?? "" : tache?.responsable ?? "");
  const [type, setType] = useState<Tache["type"]>(
    initial?.type ?? tache?.type ?? (autoriserJalons ? typeInitial : typeInitial === "jalon" ? "tache" : typeInitial));
  const [erreurs, setErreurs] = useState<Erreurs>({});
  const [avis, setAvis] = useState("");
  const titreRef = useRef<HTMLInputElement | null>(null);
  const dureeRef = useRef<HTMLInputElement | null>(null);
  const debutRef = useRef<HTMLInputElement | null>(null);
  const progressionRef = useRef<HTMLInputElement | null>(null);
  const contrainteRef = useRef<HTMLSelectElement | null>(null);

  const groupe = (tache?.type ?? type) === "groupe";

  useEffect(() => {
    titreRef.current?.focus();
  }, []);

  function champsCourants(): ChampsTache {
    return {
      title,
      duration_days: type === "jalon" || groupe ? 0 : Number(duree),
      ...(tache ? {} : { type }),
      ...(progression !== String(tache?.avancement ?? 0) ? { progress: Number(progression) } : {}),
      start_date: debut || null,
      constraint_code: code === "" ? null : Number(code),
      constraint_date: code === "" ? null : dateContrainte || null,
      priority: priorite,
      responsible_id: responsable || null,
    };
  }

  function soumettre(intention: IntentionTache) {
    if (lectureSeule) return;
    if (tache && groupe && !modeDialogue) {
      setAvis("Une tâche récapitulative n'a pas de durée propre : modifiez ses tâches.");
      return;
    }
    const champs = champsCourants();
    const trouvees = validerTache(champs);
    setErreurs(trouvees);
    if (Object.keys(trouvees).length) {
      if (trouvees.title) titreRef.current?.focus();
      else if (trouvees.duration_days) dureeRef.current?.focus();
      else if (trouvees.progress) progressionRef.current?.focus();
      else if (trouvees.start_date) debutRef.current?.focus();
      else contrainteRef.current?.focus();
      return;
    }
    const final = intention === "jalon" || type === "jalon" || type === "groupe" ? { ...champs, duration_days: 0 } : champs;
    onValider(final, intention);
  }

  return (
    <form
      className="gantt-tache-editeur"
      aria-label={tache ? "Édition de la tâche" : "Nouvelle tâche"}
      noValidate
      onChange={onBrouillon}
      onSubmit={(event) => {
        event.preventDefault();
        soumettre(tache ? "modifier" : "creer");
      }}
      onKeyDown={(event) => {
        if (!modeDialogue && event.key === "Escape") {
          event.stopPropagation();
          onFermer();
        }
      }}
    >
      {!modeDialogue && <h4>{tache ? `Modifier ${tache.nom}` : "Nouvelle tâche"}</h4>}
      {parent && <p className="gantt-tache-parent">Dans {parent.nom}</p>}

      <fieldset disabled={lectureSeule} className="gantt-editor-fields">
      <label className="gantt-tache-titre">
        Titre
        <input
          ref={titreRef}
          value={title}
          maxLength={255}
          aria-invalid={!!erreurs.title || undefined}
          aria-describedby={erreurs.title ? "gantt-tache-erreur-title" : undefined}
          onChange={(event) => setTitle(event.target.value)}
        />
      </label>

      {!tache && (
        <label>
          Type
          <select value={type} onChange={(event) => setType(event.target.value as Tache["type"])}>
            <option value="tache">Tâche</option>
            {autoriserJalons && <option value="jalon">Jalon</option>}
            <option value="groupe">Groupe récapitulatif</option>
          </select>
        </label>
      )}

      {(!modeDialogue || type === "tache") && <><label>
        Durée en jours ouvrés
        <input
          ref={dureeRef}
          type="number"
          inputMode="numeric"
          step={1}
          min={0}
          max={10_000}
          value={duree}
          aria-invalid={!!erreurs.duration_days || undefined}
          aria-describedby={erreurs.duration_days ? "gantt-tache-erreur-duration" : "gantt-tache-duree-aide"}
          onChange={(event) => setDuree(event.target.value)}
        />
      </label>
      <small id="gantt-tache-duree-aide">La fin découle de la durée et du calendrier du projet.</small></>}

      {(modeDialogue ? type === "tache" : tache?.type !== "jalon") && (
        <label>
          Avancement (%)
          <input ref={progressionRef} type="number" min={0} max={100} step={1}
            value={progression} disabled={lectureSeule}
            aria-invalid={!!erreurs.progress || undefined}
            aria-describedby={erreurs.progress ? "gantt-tache-progression-erreur" : undefined}
            onChange={event => setProgression(event.target.value)}
          />
        </label>
      )}
      {erreurs.progress && <p id="gantt-tache-progression-erreur" role="alert">{erreurs.progress}</p>}

      {(!modeDialogue || !groupe) && <label>
        {modeDialogue && type === "jalon" ? "Date prévisionnelle" : "Début"}
        <input
          ref={debutRef}
          type="date"
          value={debut}
          aria-invalid={!!erreurs.start_date || undefined}
          aria-describedby={erreurs.start_date ? "gantt-tache-erreur-start" : undefined}
          onChange={(event) => setDebut(event.target.value)}
        />
      </label>}
      {datesJalon?.contractuelle && <p>Date contractuelle · {dateFr(datesJalon.contractuelle)}</p>}
      {datesJalon?.reelle && <p>Date réelle · {dateFr(datesJalon.reelle)}</p>}

      {(!modeDialogue || (!jalonMetier && (type === "tache" || (tache && type === "jalon")))) && <><label>
        Contrainte
        <select
          ref={contrainteRef}
          value={code}
          aria-invalid={!!erreurs.constraint || undefined}
          aria-describedby={erreurs.constraint ? "gantt-tache-erreur-constraint" : "gantt-tache-contrainte-aide"}
          onChange={(event) => setCode(event.target.value)}
        >
          {CONTRAINTES.map((contrainte) => (
            <option key={contrainte.code} value={contrainte.code}>
              {contrainte.libelle}
            </option>
          ))}
        </select>
      </label>
      <small id="gantt-tache-contrainte-aide">
        Seule la date imposée déplace le début ; les autres codes sont conservés et signalés.
      </small>

      {code !== "" && (
        <label>
          Date de la contrainte
          <input
            type="date"
            value={dateContrainte}
            aria-invalid={!!erreurs.constraint || undefined}
            aria-describedby={erreurs.constraint ? "gantt-tache-erreur-constraint" : undefined}
            onChange={(event) => setDateContrainte(event.target.value)}
          />
        </label>
      )}

      <label>
        Priorité
        <select value={priorite} onChange={(event) => setPriorite(event.target.value as Priorite)}>
          {PRIORITES.map((valeur) => (
            <option key={valeur.id} value={valeur.id}>
              {valeur.libelle}
            </option>
          ))}
        </select>
      </label>

      <label>
        Responsable
        <select value={responsable} onChange={(event) => setResponsable(event.target.value)}>
          <option value="">Aucun</option>
          {responsables.map((personne) => (
            <option key={personne.cle} value={personne.cle}>
              {personne.nom}
            </option>
          ))}
        </select>
      </label>

      </>}
      {type === "jalon" && (
        <p className="gantt-tache-note">Un jalon ne dure pas : sa durée reste à zéro.</p>
      )}

      {Object.entries(erreurs).map(([champ, message]) => (
        <p key={champ} className="gantt-tache-erreur" id={`gantt-tache-erreur-${champ}`} role="alert">
          {message}
        </p>
      ))}
      {avis && (
        <p className="gantt-tache-erreur" role="status">
          {avis}
        </p>
      )}

      </fieldset>
      <div className="gantt-tache-actions">
        <button type="submit" className="button primary sm" disabled={lectureSeule}>
          {modeDialogue ? "Voir l’aperçu" : tache ? "Enregistrer la tâche" : "Créer la tâche"}
        </button>
        {tache && tache.type === "tache" && autoriserJalons && (
          <button type="button" className="button secondary sm" disabled={lectureSeule} onClick={() => soumettre("jalon")}>
            Convertir en jalon
          </button>
        )}
        {tache && (
          <button
            type="button"
            className="button secondary sm"
            disabled={lectureSeule}
            onClick={() => soumettre("dupliquer")}
          >
            Dupliquer
          </button>
        )}
        <button type="button" className="button secondary sm" onClick={onFermer}>
          Annuler
        </button>
      </div>
    </form>
  );
}
