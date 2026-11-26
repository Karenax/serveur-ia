import { useEffect, useRef, useState } from "react";
import { apercuFormat, type ApercuFormat } from "../../lib/gantt/api";
import type { Operation } from "../../lib/gantt/types";

export type FormatEchange = "csv" | "xlsx" | "mspdi";

const FORMATS = {
  csv: { nom: "CSV", extension: ".csv" },
  xlsx: { nom: "Classeur Excel", extension: ".xlsx" },
  mspdi: { nom: "Microsoft Project", extension: ".xml" },
};

type Props = {
  format: FormatEchange;
  projectId: string;
  canImport: boolean;
  canExport: boolean;
  onValider: (operations: Operation[]) => void;
  onExporter: () => void;
  onFermer: () => void;
};

export function FormatExchange({ format, projectId, canImport, canExport, onValider, onExporter, onFermer }: Props) {
  const { nom, extension } = FORMATS[format];
  const [apercu, setApercu] = useState<ApercuFormat | null>(null);
  const [erreur, setErreur] = useState("");
  const [chargement, setChargement] = useState(false);
  const lecture = useRef<AbortController | null>(null);

  useEffect(() => () => lecture.current?.abort(), []);

  async function lire(fichier: File) {
    const controleur = new AbortController();
    lecture.current?.abort();
    lecture.current = controleur;
    setApercu(null);
    setErreur("");
    setChargement(true);
    try {
      const resultat = await apercuFormat(projectId, format, fichier, controleur.signal);
      if (!controleur.signal.aborted) setApercu(resultat);
    } catch (probleme) {
      if (!controleur.signal.aborted) {
        setErreur(probleme instanceof Error ? probleme.message : "Le fichier n’a pas pu être lu.");
      }
    } finally {
      if (!controleur.signal.aborted) setChargement(false);
    }
  }

  return (
    <section className="gantt-gan" aria-label={`Échange ${nom}`}>
      <h4>{nom}</h4>
      {format === "mspdi" && <p>Choisissez un fichier XML exporté par Microsoft Project.</p>}
      {canImport && (
        <label>
          Fichier {extension}
          <input type="file" accept={extension} onChange={event => {
            const fichier = event.currentTarget.files?.[0];
            event.currentTarget.value = "";
            if (fichier) void lire(fichier);
          }} />
        </label>
      )}
      {chargement && <p role="status">Lecture du fichier…</p>}
      {erreur && <p role="alert">{erreur}</p>}
      {apercu && (
        <>
          <p>{apercu.operations.length} opération(s) à vérifier.</p>
          {[...apercu.refus, ...apercu.rapport, ...apercu.avertissements].map((message, index) =>
            <p key={`${index}-${message}`}>{message}</p>,
          )}
          <button type="button" className="button primary sm" disabled={!apercu.operations.length || !canImport}
            onClick={() => onValider(apercu.operations)}>
            Vérifier les modifications
          </button>
        </>
      )}
      {canExport && <button type="button" className="button secondary sm" onClick={onExporter}>Exporter {extension}</button>}
      <button type="button" className="button secondary sm" onClick={onFermer}>Fermer</button>
    </section>
  );
}
