/**
 * Options du rapport PDF (GAN-G08).
 *
 * Le navigateur ne compose pas de PDF : l'écran choisit les sections, le papier,
 * l'orientation, l'échelle et la pagination, puis annonce ce que le fichier
 * contiendra. Le PDF est écrit par `gantt/reports/pdf.py`, qui garde le texte
 * extractible et produit les mêmes octets pour la même révision.
 */
import { useState } from "react";
import { SECTIONS, type SectionRapport } from "./HtmlReportOptions";

export type FormatPdf = "a4" | "a3" | "letter";
export type OrientationPdf = "portrait" | "paysage";
export type OptionsRapportPdf = {
  sections: SectionRapport[];
  format: FormatPdf;
  orientation: OrientationPdf;
  echelle: number;
  pagination: boolean;
};

export const FORMATS: { cle: FormatPdf; nom: string; detail: string }[] = [
  { cle: "a4", nom: "A4", detail: "210 × 297 mm" },
  { cle: "a3", nom: "A3", detail: "297 × 420 mm" },
  { cle: "letter", nom: "Lettre", detail: "216 × 279 mm" },
];

export const ORIENTATIONS: { cle: OrientationPdf; nom: string }[] = [
  { cle: "portrait", nom: "Portrait" },
  { cle: "paysage", nom: "Paysage" },
];

export const ECHELLES_PDF = [50, 75, 100, 125, 150];

export const OPTIONS_PDF_DEFAUT: OptionsRapportPdf = {
  sections: ["synthese", "taches", "diagramme"],
  format: "a4",
  orientation: "portrait",
  echelle: 100,
  pagination: true,
};

type Props = {
  revision: number;
  titre?: string;
  canExport?: boolean;
  onPreparer: (options: OptionsRapportPdf, message: string) => void;
  onFermer: () => void;
};

const ordonnees = (sections: SectionRapport[]) =>
  SECTIONS.map((section) => section.cle).filter((cle) => sections.includes(cle));

export function resumePdf(options: OptionsRapportPdf): string {
  const format = FORMATS.find((valeur) => valeur.cle === options.format)?.nom ?? options.format;
  const orientation = options.orientation === "paysage" ? "paysage" : "portrait";
  const pages = options.pagination ? "pages numérotées" : "sans pagination";
  return `${options.sections.length} section(s) · ${format} ${orientation} · échelle ${options.echelle} % · ${pages}`;
}

export function PdfReportOptions({
  revision,
  titre = "Planning",
  canExport = true,
  onPreparer,
  onFermer,
}: Props) {
  const [options, setOptions] = useState<OptionsRapportPdf>(OPTIONS_PDF_DEFAUT);
  const vide = options.sections.length === 0;

  const modifier = (partiel: Partial<OptionsRapportPdf>) =>
    setOptions((courant) => ({ ...courant, ...partiel }));

  const basculer = (section: SectionRapport) =>
    modifier({
      sections: ordonnees(
        options.sections.includes(section)
          ? options.sections.filter((valeur) => valeur !== section)
          : [...options.sections, section],
      ),
    });

  return (
    <section className="gantt-pdf" aria-label="Rapport PDF">
      <h4>Rapport PDF</h4>
      <p className="gantt-pdf-aide">
        Le texte du PDF reste sélectionnable et la même révision donne le même fichier. Le
        navigateur ne sait pas afficher l'aperçu : le document est écrit par l'exporteur du
        serveur.
      </p>

      <fieldset className="gantt-pdf-sections">
        <legend>Sections</legend>
        {SECTIONS.map((section) => (
          <label key={section.cle} className="gantt-pdf-case">
            <input
              type="checkbox"
              checked={options.sections.includes(section.cle)}
              onChange={() => basculer(section.cle)}
            />
            <span>{section.nom}</span>
          </label>
        ))}
      </fieldset>

      <div className="gantt-pdf-reglages">
        <label>
          Papier
          <select
            value={options.format}
            onChange={(event) => modifier({ format: event.target.value as FormatPdf })}
          >
            {FORMATS.map((format) => (
              <option key={format.cle} value={format.cle}>
                {format.nom} — {format.detail}
              </option>
            ))}
          </select>
        </label>
        <label>
          Orientation
          <select
            value={options.orientation}
            onChange={(event) =>
              modifier({ orientation: event.target.value as OrientationPdf })
            }
          >
            {ORIENTATIONS.map((orientation) => (
              <option key={orientation.cle} value={orientation.cle}>
                {orientation.nom}
              </option>
            ))}
          </select>
        </label>
        <label>
          Échelle du diagramme
          <select
            value={options.echelle}
            onChange={(event) => modifier({ echelle: Number(event.target.value) })}
          >
            {ECHELLES_PDF.map((echelle) => (
              <option key={echelle} value={echelle}>
                {echelle} %
              </option>
            ))}
          </select>
        </label>
        <label className="gantt-pdf-case">
          <input
            type="checkbox"
            checked={options.pagination}
            onChange={(event) => modifier({ pagination: event.target.checked })}
          />
          Pagination
        </label>
      </div>

      <p className="gantt-pdf-resume">{`${titre} · révision ${revision} · ${resumePdf(options)}`}</p>

      {vide && (
        <p className="gantt-pdf-erreur" role="alert">
          Choisissez au moins une section : un PDF sans section ne dirait rien.
        </p>
      )}

      {!options.pagination && !vide && (
        <p className="gantt-pdf-avis">
          Sans pagination, les pages ne portent pas leur numéro : un document long devient plus
          difficile à suivre.
        </p>
      )}

      <div className="gantt-pdf-actions">
        <button
          type="button"
          className="button primary sm"
          disabled={!canExport || vide}
          onClick={() =>
            onPreparer(
              options,
              `${resumePdf(options)} préparé pour la révision ${revision}. Le PDF est écrit par l'exporteur du serveur : aucune route ne le renvoie encore dans Kiara.`,
            )
          }
        >
          Préparer le PDF
        </button>
        <button type="button" className="button secondary sm" onClick={onFermer}>
          Fermer
        </button>
      </div>
    </section>
  );
}
