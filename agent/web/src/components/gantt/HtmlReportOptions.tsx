/**
 * Options du rapport HTML (GAN-G07).
 *
 * L'écran ne compose pas le document : il choisit les sections et le thème, puis
 * annonce ce que le fichier contiendra. Le rapport lui-même est écrit par
 * `gantt/reports/html.py`, un fichier unique sans dépendance distante — c'est
 * cette autonomie qui rend la promesse « lisible hors réseau » vérifiable.
 */
import { useState } from "react";

export type SectionRapport = "synthese" | "taches" | "ressources" | "calendrier" | "diagramme";
export type ThemeRapport = "clair" | "sombre";
export type OptionsRapportHtml = { sections: SectionRapport[]; theme: ThemeRapport };

export const SECTIONS: { cle: SectionRapport; nom: string; detail: string }[] = [
  { cle: "synthese", nom: "Synthèse", detail: "comptes, durée cumulée, avancement moyen" },
  { cle: "taches", nom: "Tâches", detail: "tableau des lignes de la projection" },
  { cle: "ressources", nom: "Ressources", detail: "nom, rôle et courriel" },
  { cle: "calendrier", nom: "Calendrier", detail: "jours travaillés et jours fériés" },
  { cle: "diagramme", nom: "Diagramme", detail: "planning en image vectorielle" },
];

export const OPTIONS_DEFAUT: OptionsRapportHtml = {
  sections: SECTIONS.map((section) => section.cle),
  theme: "clair",
};

type Props = {
  revision: number;
  titre?: string;
  canExport?: boolean;
  onPreparer: (options: OptionsRapportHtml, message: string) => void;
  onFermer: () => void;
};

const ordonnees = (sections: SectionRapport[]) =>
  SECTIONS.map((section) => section.cle).filter((cle) => sections.includes(cle));

export function resumeRapport(options: OptionsRapportHtml): string {
  const noms = SECTIONS.filter((section) => options.sections.includes(section.cle)).map(
    (section) => section.nom,
  );
  const theme = options.theme === "sombre" ? "thème sombre" : "thème clair";
  return `${noms.length} section(s) — ${noms.join(", ")} — ${theme}`;
}

export function HtmlReportOptions({
  revision,
  titre = "Planning",
  canExport = true,
  onPreparer,
  onFermer,
}: Props) {
  const [options, setOptions] = useState<OptionsRapportHtml>(OPTIONS_DEFAUT);
  const vide = options.sections.length === 0;

  const basculer = (section: SectionRapport) =>
    setOptions((courant) => ({
      ...courant,
      sections: ordonnees(
        courant.sections.includes(section)
          ? courant.sections.filter((valeur) => valeur !== section)
          : [...courant.sections, section],
      ),
    }));

  return (
    <section className="gantt-html" aria-label="Rapport HTML">
      <h4>Rapport HTML</h4>
      <p className="gantt-html-aide">
        Un fichier unique, ouvrable sans réseau : styles et diagramme sont dans le document,
        aucune image ni police distante. Les noms de tâches sont affichés comme du texte.
      </p>

      <fieldset className="gantt-html-sections">
        <legend>Sections</legend>
        {SECTIONS.map((section) => (
          <label key={section.cle} className="gantt-html-case">
            <input
              type="checkbox"
              checked={options.sections.includes(section.cle)}
              onChange={() => basculer(section.cle)}
            />
            <span>
              {section.nom}
              <span className="gantt-html-detail"> · {section.detail}</span>
            </span>
          </label>
        ))}
      </fieldset>

      <fieldset className="gantt-html-theme">
        <legend>Thème</legend>
        <label className="gantt-html-case">
          <input
            type="radio"
            name="theme-rapport"
            value="clair"
            checked={options.theme === "clair"}
            onChange={() => setOptions((courant) => ({ ...courant, theme: "clair" }))}
          />
          Clair
        </label>
        <label className="gantt-html-case">
          <input
            type="radio"
            name="theme-rapport"
            value="sombre"
            checked={options.theme === "sombre"}
            onChange={() => setOptions((courant) => ({ ...courant, theme: "sombre" }))}
          />
          Sombre
        </label>
      </fieldset>

      <p className="gantt-html-resume">
        {`${titre} · révision ${revision} · ${resumeRapport(options)}`}
      </p>

      {vide && (
        <p className="gantt-html-erreur" role="alert">
          Choisissez au moins une section : un rapport sans section ne dirait rien.
        </p>
      )}

      <div className="gantt-html-actions">
        <button
          type="button"
          className="button primary sm"
          disabled={!canExport || vide}
          onClick={() =>
            onPreparer(
              options,
              `${resumeRapport(options)} préparé pour la révision ${revision}. Le fichier HTML est écrit par l'exporteur du serveur : aucune route ne le renvoie encore dans Kiara.`,
            )
          }
        >
          Préparer le rapport
        </button>
        <button type="button" className="button secondary sm" onClick={onFermer}>
          Fermer
        </button>
      </div>
    </section>
  );
}
