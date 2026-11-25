/**
 * Import d'un calendrier iCalendar (GAN-G04).
 *
 * L'écran montre les événements lus, les jours concernés et les refus. La
 * politique de doublon est explicite : signaler, remplacer ou ignorer. Rien n'est
 * importé sans que les jours apparaissent d'abord.
 */
import { useState } from "react";

type Props = {
  joursExistants?: string[];
  canEdit?: boolean;
  onRetenir: (jours: string[], message: string) => void;
  onFermer: () => void;
};

type Resume = {
  evenements: { uid: string; resume: string; debut: string; occurrences: string[] }[];
  jours: string[];
  rapport: string[];
  refus: string[];
};

const analyser = (contenu: string, politique: "signaler" | "remplacer" | "ignorer"): Resume | { erreur: string } => {
  const lignes = contenu.replace(/\r\n/g, "\n").split("\n");
  if (!contenu.includes("BEGIN:VCALENDAR")) return { erreur: "Contenu sans BEGIN:VCALENDAR." };
  const evenements: Resume["evenements"] = [];
  const rapport: string[] = [];
  const refus: string[] = [];
  let courant: Record<string, string> | null = null;
  let exceptions: string[] = [];
  const enDate = (valeur: string) => {
    const jour = valeur.split("T")[0];
    return jour.length === 8 ? `${jour.slice(0, 4)}-${jour.slice(4, 6)}-${jour.slice(6, 8)}` : "";
  };
  for (const ligne of lignes) {
    if (ligne === "BEGIN:VEVENT") {
      courant = {};
      exceptions = [];
      continue;
    }
    if (ligne === "END:VEVENT") {
      if (!courant) continue;
      const debut = enDate(courant.DTSTART ?? "");
      if (!debut) {
        refus.push(`${courant.UID ?? "événement"} : DTSTART absent, ignoré`);
        courant = null;
        continue;
      }
      const rrule = courant.RRULE ?? "";
      let occurrences: string[] = [];
      if (rrule) {
        if (!rrule.includes("FREQ=WEEKLY")) {
          refus.push(`${courant.UID ?? "événement"} : récurrence non prise en charge`);
        } else {
          const compte = /COUNT=(\d+)/.exec(rrule);
          const nombre = compte ? Number(compte[1]) : 8;
          const date = new Date(`${debut}T00:00:00Z`);
          for (let rang = 0; rang < nombre; rang += 1) {
            occurrences.push(date.toISOString().slice(0, 10));
            date.setUTCDate(date.getUTCDate() + 7);
          }
          rapport.push(`${courant.UID ?? "événement"} : ${occurrences.length} occurrence(s)`);
        }
      }
      occurrences = occurrences.filter((jour) => !exceptions.includes(jour));
      if (exceptions.length > 0) {
        rapport.push(`${courant.UID ?? "événement"} : ${exceptions.length} exception(s) retirée(s)`);
      }
      const uid = courant.UID ?? `evt-${evenements.length + 1}`;
      if (evenements.some((valeur) => valeur.uid === uid)) {
        if (politique === "ignorer") {
          rapport.push(`${uid} : doublon ignoré`);
        } else if (politique === "signaler") {
          refus.push(`${uid} : doublon dans le fichier`);
        } else {
          evenements.splice(
            evenements.findIndex((valeur) => valeur.uid === uid),
            1,
            { uid, resume: courant.SUMMARY ?? uid, debut, occurrences },
          );
          rapport.push(`${uid} : doublon remplacé`);
        }
      } else {
        evenements.push({ uid, resume: courant.SUMMARY ?? uid, debut, occurrences });
      }
      courant = null;
      continue;
    }
    if (!courant) continue;
    const [nom, ...reste] = ligne.split(":");
    if (nom.startsWith("EXDATE")) {
      exceptions = (reste.join(":").split(",") as string[]).map(enDate).filter(Boolean);
      continue;
    }
    courant[nom.split(";")[0].toUpperCase()] = reste.join(":");
  }
  const jours = [...new Set(evenements.flatMap((valeur) => (valeur.occurrences.length ? valeur.occurrences : [valeur.debut])))].sort();
  return { evenements, jours, rapport, refus };
};

export function CalendarImport({ joursExistants = [], canEdit = true, onRetenir, onFermer }: Props) {
  const [contenu, setContenu] = useState("");
  const [politique, setPolitique] = useState<"signaler" | "remplacer" | "ignorer">("signaler");
  const [resultat, setResultat] = useState<Resume | { erreur: string } | null>(null);

  const dejaFeries =
    resultat && "jours" in resultat
      ? resultat.jours.filter((jour) => joursExistants.includes(jour))
      : [];

  return (
    <section className="gantt-ical" aria-label="Import iCalendar">
      <h4>Import d'un calendrier iCalendar</h4>
      <p className="gantt-ical-aide">
        Les événements et leurs récurrences deviennent des jours fériés ou des exceptions. La
        politique de doublon s'applique dans le fichier, avant tout import.
      </p>

      <label>
        Politique de doublon
        <select
          value={politique}
          disabled={!canEdit}
          onChange={(event) => setPolitique(event.target.value as typeof politique)}
        >
          <option value="signaler">Signaler</option>
          <option value="remplacer">Remplacer</option>
          <option value="ignorer">Ignorer</option>
        </select>
      </label>

      <label>
        Contenu .ics
        <textarea
          value={contenu}
          rows={5}
          disabled={!canEdit}
          onChange={(event) => {
            setContenu(event.target.value);
            setResultat(null);
          }}
        />
      </label>
      <button
        type="button"
        className="button secondary sm"
        disabled={!canEdit}
        onClick={() => setResultat(analyser(contenu, politique))}
      >
        Analyser
      </button>

      {resultat && "erreur" in resultat && (
        <p className="gantt-ical-erreur" role="alert">
          {resultat.erreur}
        </p>
      )}

      {resultat && "jours" in resultat && (
        <div className="gantt-ical-apercu">
          <p className="gantt-ical-detail">
            {resultat.evenements.length} événement(s), {resultat.jours.length} jour(s) concerné(s)
            {dejaFeries.length > 0 ? `, dont ${dejaFeries.length} déjà férié(s)` : ""}.
          </p>
          <ul className="gantt-ical-liste">
            {resultat.evenements.map((evenement) => (
              <li key={evenement.uid}>
                {evenement.resume} · {evenement.debut}
                {evenement.occurrences.length > 1 ? ` et ${evenement.occurrences.length - 1} autre(s)` : ""}
              </li>
            ))}
          </ul>
          {resultat.refus.length > 0 && (
            <ul className="gantt-ical-refus" role="alert">
              {resultat.refus.map((message) => (
                <li key={message}>{message}</li>
              ))}
            </ul>
          )}
          <button
            type="button"
            className="button primary sm"
            disabled={!canEdit || resultat.jours.length === 0}
            onClick={() =>
              onRetenir(
                resultat.jours,
                `${resultat.jours.length} jour(s) iCalendar prêts à devenir des jours fériés.`,
              )
            }
          >
            Retenir ces jours
          </button>
        </div>
      )}

      <div className="gantt-ical-actions">
        <button type="button" className="button secondary sm" onClick={onFermer}>
          Fermer
        </button>
      </div>
    </section>
  );
}
