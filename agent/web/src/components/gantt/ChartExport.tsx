/**
 * Export d'images et impression (GAN-G06).
 *
 * L'aperçu reprend la géométrie de `gantt/reports/images.py` : même largeur, même
 * échelle, mêmes bandes de page, même légende. Il sert à choisir avant d'écrire le
 * fichier, pas à le remplacer : le PNG et le JPEG sont produits par l'exporteur du
 * serveur, parce qu'un rendu canvas ne garantirait ni les mêmes polices ni les
 * mêmes octets. L'impression passe par l'aperçu du système (`window.print`).
 */
import { useState } from "react";
import type { TacheProjetee } from "../../lib/gantt/types";
import type { GroupeCharge } from "../../lib/gantt/resourceLoad";

export type ProfilImage = {
  format: "png" | "jpeg";
  largeur: number;
  echelle: number;
  fond: "clair" | "papier" | "sombre";
  legende: boolean;
  rendu: "gantt" | "charge";
};

export const PROFIL_DEFAUT: ProfilImage = {
  format: "png",
  largeur: 1494,
  echelle: 4,
  fond: "clair",
  legende: true,
  rendu: "gantt",
};

export const LARGEURS = [800, 1200, 1494, 2400];
export const ECHELLES = [2, 4, 6, 8, 12];
export const HAUTEUR_PAGE = 1400;
export const PAGES_MAX = 20;
export const RANGEE = 26;
export const ENTETE = 74;
export const PIED = 34;
export const BANDE = 60;

const FONDS: Record<ProfilImage["fond"], { fond: string; encre: string; grille: string }> = {
  clair: { fond: "#ffffff", encre: "#1c2026", grille: "#e2e2e2" },
  papier: { fond: "#faf9f6", encre: "#1c2026", grille: "#dbd8d0" },
  sombre: { fond: "#20242c", encre: "#e8eaee", grille: "#3a404a" },
};

const TACHE = "#3a6ec4";
const REALISE = "#204a94";
const GROUPE = "#464c56";
const JALON = "#a86018";
const CHARGE = "#528cbe";
const CAPACITE = "#787c84";
const SURCHARGE = "#ba3030";

type Props = {
  taches: TacheProjetee[];
  groupesCharge?: GroupeCharge[];
  titre?: string;
  revision: number;
  empreinte?: string;
  canExport?: boolean;
  onPreparer: (profil: ProfilImage, message: string) => void;
  onFermer: () => void;
};

export type Geometrie = {
  origine: string | null;
  jours: number;
  echelle: number;
  pages: number;
  lignesParPage: number;
  hauteur: number;
  avertissements: string[];
};

const enJours = (a: string, b: string) =>
  Math.round((Date.parse(`${b}T00:00:00Z`) - Date.parse(`${a}T00:00:00Z`)) / 86_400_000);

/** Géométrie de l'image : période, échelle retenue, pages et mises en garde. */
export function geometrie(taches: TacheProjetee[], profil: ProfilImage): Geometrie {
  const avertissements: string[] = [];
  const debuts = taches
    .map((tache) => tache.debut)
    .filter((valeur): valeur is string => Boolean(valeur))
    .sort();
  const origine = debuts.length ? debuts[0] : null;
  let fin = origine;
  for (const tache of taches) {
    if (!tache.debut) continue;
    const terme = new Date(Date.parse(`${tache.debut}T00:00:00Z`));
    terme.setUTCDate(terme.getUTCDate() + Math.max(tache.duree, 1));
    const iso = terme.toISOString().slice(0, 10);
    if (!fin || iso > fin) fin = iso;
  }
  const jours = origine && fin ? Math.max(1, enJours(origine, fin)) : 1;
  const place = profil.largeur - 48 - Math.min(260, Math.max(120, (profil.largeur - 48) / 3));
  let echelle = profil.echelle;
  if (jours * echelle > place) {
    const reduite = Math.max(0.5, place / jours);
    avertissements.push(
      `Échelle réduite de ${echelle} à ${reduite.toFixed(2)} px/jour pour tenir dans ${profil.largeur} px.`,
    );
    echelle = reduite;
  } else if (taches.length > 0 && jours * echelle < place / 2) {
    avertissements.push(
      `Le diagramme n'occupe que ${Math.round(((jours * echelle) / place) * 100)} % de la largeur : augmentez l'échelle.`,
    );
  }
  const disponibles = HAUTEUR_PAGE - ENTETE - PIED - (profil.legende ? BANDE : 0);
  const lignesParPage = Math.max(1, Math.floor(disponibles / RANGEE));
  const pages = Math.max(1, Math.ceil(taches.length / lignesParPage));
  const hauteur = ENTETE + Math.max(1, taches.length) * RANGEE + 30 +
    (profil.legende ? BANDE : 0) + PIED;
  if (profil.format === "jpeg") {
    avertissements.push("JPEG écrit sur fond opaque, sans transparence.");
  }
  return { origine, jours, echelle, pages, lignesParPage, hauteur, avertissements };
}

export function resume(profil: ProfilImage, calcul: Geometrie): string {
  const pages = calcul.pages > 1 ? `, ${calcul.pages} pages` : "";
  const format = profil.format === "jpeg" ? "JPEG" : "PNG";
  return `${format} ${profil.largeur} × ${calcul.hauteur} px${pages} · ${calcul.echelle.toFixed(2)} px/jour`;
}

const basculerImpression = (actif: boolean) => {
  if (typeof document === "undefined") return;
  document.body.classList.toggle("gantt-impression", actif);
};

export function ChartExport({
  taches,
  groupesCharge = [],
  titre = "Planning",
  revision,
  empreinte = "",
  canExport = true,
  onPreparer,
  onFermer,
}: Props) {
  const [profil, setProfil] = useState<ProfilImage>(PROFIL_DEFAUT);
  const calcul = geometrie(taches, profil);
  const couleurs = FONDS[profil.fond];
  const marge = 24;
  const colonne = Math.min(260, Math.max(120, (profil.largeur - 48) / 3));
  const x0 = marge + colonne;
  const place = profil.largeur - 48 - colonne;
  const tropDePages = calcul.pages > PAGES_MAX;
  const chargeAbsente = profil.rendu === "charge" && groupesCharge.length === 0;
  const bloquant = tropDePages || chargeAbsente;

  const barres = taches
    .filter((tache) => tache.debut)
    .slice(0, calcul.lignesParPage);

  const modifier = (partiel: Partial<ProfilImage>) =>
    setProfil((courant) => ({ ...courant, ...partiel }));

  return (
    <section className="gantt-image" aria-label="Export d'images">
      <h4>Images et impression</h4>
      <p className="gantt-image-aide">
        Choisissez le format, la largeur et l'échelle. Une plage trop longue est découpée en
        pages plutôt que réduite à l'illisible.
      </p>

      <div className="gantt-image-reglages">
        <label>
          Contenu
          <select
            value={profil.rendu}
            onChange={(event) => modifier({ rendu: event.target.value as ProfilImage["rendu"] })}
          >
            <option value="gantt">Diagramme du planning</option>
            <option value="charge">Charge des ressources</option>
          </select>
        </label>
        <label>
          Format
          <select
            value={profil.format}
            onChange={(event) => modifier({ format: event.target.value as ProfilImage["format"] })}
          >
            <option value="png">PNG</option>
            <option value="jpeg">JPEG</option>
          </select>
        </label>
        <label>
          Largeur
          <select
            value={profil.largeur}
            onChange={(event) => modifier({ largeur: Number(event.target.value) })}
          >
            {LARGEURS.map((largeur) => (
              <option key={largeur} value={largeur}>
                {largeur} px
              </option>
            ))}
          </select>
        </label>
        <label>
          Échelle
          <select
            value={profil.echelle}
            onChange={(event) => modifier({ echelle: Number(event.target.value) })}
          >
            {ECHELLES.map((echelle) => (
              <option key={echelle} value={echelle}>
                {echelle} px par jour
              </option>
            ))}
          </select>
        </label>
        <label>
          Fond
          <select
            value={profil.fond}
            onChange={(event) => modifier({ fond: event.target.value as ProfilImage["fond"] })}
          >
            <option value="clair">Clair</option>
            <option value="papier">Papier</option>
            <option value="sombre">Sombre</option>
          </select>
        </label>
        <label className="gantt-image-case">
          <input
            type="checkbox"
            checked={profil.legende}
            onChange={(event) => modifier({ legende: event.target.checked })}
          />
          Légende
        </label>
      </div>

      <p className="gantt-image-resume">{resume(profil, calcul)}</p>

      {calcul.avertissements.length > 0 && (
        <ul className="gantt-image-aversissements">
          {calcul.avertissements.map((message) => (
            <li key={message}>{message}</li>
          ))}
        </ul>
      )}

      {chargeAbsente && (
        <p className="gantt-image-erreur" role="alert">
          Aucune charge calculée : ouvrez la charge des ressources avant d'exporter une image
          de charge.
        </p>
      )}

      {tropDePages && (
        <p className="gantt-image-erreur" role="alert">
          {calcul.pages} pages nécessaires, {PAGES_MAX} autorisées : réduisez la plage de tâches
          ou augmentez la hauteur d'une page.
        </p>
      )}

      <div className="gantt-image-impression">
        <svg
          className="gantt-image-apercu"
          role="img"
          aria-label={`Aperçu de l'image ${profil.largeur} pixels`}
          viewBox={`0 0 ${profil.largeur} ${calcul.hauteur}`}
          preserveAspectRatio="xMinYMin meet"
        >
          <rect width={profil.largeur} height={calcul.hauteur} fill={couleurs.fond} />
          <text x={marge} y={30} fill={couleurs.encre} fontSize={20} fontWeight={600}>
            {titre}
          </text>
          <text x={marge} y={52} fill={couleurs.encre} fontSize={13}>
            {calcul.origine ? `À partir du ${calcul.origine.split("-").reverse().join("/")}` : "Tout le planning"}
          </text>
          <text
            x={profil.largeur - marge}
            y={52}
            fill={couleurs.encre}
            fontSize={13}
            textAnchor="end"
          >
            {`Révision ${revision}${empreinte ? ` · empreinte ${empreinte.slice(0, 12)}` : ""} · page 1/${calcul.pages}`}
          </text>

          {profil.rendu === "gantt" && (
            <>
              {Array.from({ length: Math.ceil(calcul.jours / 7) }).map((_, rang) => (
                <line
                  key={`grille-${rang}`}
                  x1={x0 + rang * 7 * calcul.echelle}
                  y1={ENTETE}
                  x2={x0 + rang * 7 * calcul.echelle}
                  y2={ENTETE + barres.length * RANGEE + 4}
                  stroke={couleurs.grille}
                />
              ))}
              {barres.map((tache, rang) => {
                const y = ENTETE + rang * RANGEE;
                const x = tache.debut ? x0 + enJours(calcul.origine ?? tache.debut, tache.debut) * calcul.echelle : x0;
                const largeur = Math.max(tache.jalon ? 0 : 3, tache.duree * calcul.echelle);
                return (
                  <g key={tache.cle}>
                    <text x={marge} y={y + 17} fill={couleurs.encre} fontSize={12}>
                      {tache.nom}
                    </text>
                    {tache.jalon ? (
                      <polygon
                        points={`${x},${y + 6} ${x + 7},${y + 13} ${x},${y + 20} ${x - 7},${y + 13}`}
                        fill={JALON}
                      />
                    ) : (
                      <>
                        <rect x={x} y={y + 7} width={largeur} height={12} fill={TACHE} />
                        {tache.avancement > 0 && (
                          <rect
                            x={x}
                            y={y + 13}
                            width={(largeur * Math.min(100, tache.avancement)) / 100}
                            height={6}
                            fill={REALISE}
                          />
                        )}
                      </>
                    )}
                  </g>
                );
              })}
            </>
          )}

          {profil.rendu === "charge" &&
            groupesCharge.slice(0, 4).map((groupe, rang) => {
              const base = ENTETE + rang * (BANDE * 2) + BANDE;
              const maximum = Math.max(1, ...groupe.periodes.map((periode) => periode.charge));
              const largeurPeriode = place / Math.max(1, groupe.periodes.length);
              return (
                <g key={groupe.cle}>
                  <text x={marge} y={base - BANDE + 12} fill={couleurs.encre} fontSize={12}>
                    {`${groupe.nom} · ${groupe.charge.toFixed(1)} / ${groupe.capacite.toFixed(1)}`}
                  </text>
                  <line
                    x1={marge}
                    y1={base}
                    x2={profil.largeur - marge}
                    y2={base}
                    stroke={couleurs.grille}
                  />
                  {groupe.periodes.map((periode, indice) => {
                    const hauteur = (periode.charge / maximum) * (BANDE - 8);
                    const x = marge + indice * largeurPeriode;
                    return (
                      <g key={`${groupe.cle}-${periode.cle}`}>
                        <rect
                          x={x + 1}
                          y={base - hauteur}
                          width={Math.max(1, largeurPeriode - 2)}
                          height={hauteur}
                          fill={CHARGE}
                        />
                        {periode.depassement > 0 && (
                          <rect
                            x={x + 1}
                            y={base - hauteur}
                            width={Math.max(1, largeurPeriode - 2)}
                            height={3}
                            fill={SURCHARGE}
                          />
                        )}
                      </g>
                    );
                  })}
                  <line
                    x1={marge}
                    y1={base - (1 / maximum) * (BANDE - 8)}
                    x2={profil.largeur - marge}
                    y2={base - (1 / maximum) * (BANDE - 8)}
                    stroke={CAPACITE}
                    strokeDasharray="6 6"
                  />
                </g>
              );
            })}

          {profil.legende && (
            <>
              {profil.rendu === "gantt" ? (
                <>
                  <rect x={marge} y={calcul.hauteur - PIED - 26} width={22} height={8} fill={TACHE} />
                  <text x={marge + 28} y={calcul.hauteur - PIED - 18} fill={couleurs.encre} fontSize={12}>
                    Tâche
                  </text>
                  <rect x={marge + 96} y={calcul.hauteur - PIED - 26} width={22} height={8} fill={REALISE} />
                  <text x={marge + 124} y={calcul.hauteur - PIED - 18} fill={couleurs.encre} fontSize={12}>
                    Réalisé
                  </text>
                  <polygon
                    points={`${marge + 200},${calcul.hauteur - PIED - 26} ${marge + 207},${calcul.hauteur - PIED - 19} ${marge + 200},${calcul.hauteur - PIED - 12} ${marge + 193},${calcul.hauteur - PIED - 19}`}
                    fill={JALON}
                  />
                  <text x={marge + 214} y={calcul.hauteur - PIED - 18} fill={couleurs.encre} fontSize={12}>
                    Jalon
                  </text>
                  <line
                    x1={marge + 274}
                    y1={calcul.hauteur - PIED - 22}
                    x2={marge + 296}
                    y2={calcul.hauteur - PIED - 22}
                    stroke={GROUPE}
                    strokeWidth={3}
                  />
                  <text x={marge + 302} y={calcul.hauteur - PIED - 18} fill={couleurs.encre} fontSize={12}>
                    Groupe
                  </text>
                </>
              ) : (
                <>
                  <rect x={marge} y={calcul.hauteur - PIED - 26} width={14} height={12} fill={CHARGE} />
                  <text x={marge + 22} y={calcul.hauteur - PIED - 18} fill={couleurs.encre} fontSize={12}>
                    Charge
                  </text>
                  <line
                    x1={marge + 90}
                    y1={calcul.hauteur - PIED - 20}
                    x2={marge + 112}
                    y2={calcul.hauteur - PIED - 20}
                    stroke={CAPACITE}
                    strokeDasharray="6 6"
                  />
                  <text x={marge + 118} y={calcul.hauteur - PIED - 18} fill={couleurs.encre} fontSize={12}>
                    Capacité
                  </text>
                  <rect x={marge + 208} y={calcul.hauteur - PIED - 26} width={14} height={12} fill={SURCHARGE} />
                  <text x={marge + 230} y={calcul.hauteur - PIED - 18} fill={couleurs.encre} fontSize={12}>
                    Dépassement
                  </text>
                </>
              )}
            </>
          )}
        </svg>
      </div>

      <div className="gantt-image-actions">
        <button
          type="button"
          className="button primary sm"
          disabled={!canExport || bloquant}
          onClick={() =>
            onPreparer(
              profil,
              `${resume(profil, calcul)} préparé. L'image est écrite par l'exporteur du serveur : aucune route ne la renvoie encore dans Kiara.`,
            )
          }
        >
          Préparer l'image
        </button>
        <button
          type="button"
          className="button secondary sm"
          onClick={() => {
            basculerImpression(true);
            window.print();
            basculerImpression(false);
          }}
        >
          Imprimer l'aperçu
        </button>
        <button type="button" className="button secondary sm" onClick={onFermer}>
          Fermer
        </button>
      </div>
    </section>
  );
}
