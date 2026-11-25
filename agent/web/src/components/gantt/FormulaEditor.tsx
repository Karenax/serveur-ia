/**
 * Formules des colonnes calculées (GAN-F06).
 *
 * L'écran déclare une colonne calculée, vérifie son expression et montre le
 * résultat sur les lignes de la projection, en lecture seule. Une formule
 * refusée nomme la position ou le champ fautif ; un cycle entre colonnes est
 * nommé. Les colonnes coûteuses ne sont pas offertes : `cout` et `cout_saisi`
 * restent soumis à la faculté des coûts.
 */
import { useMemo, useRef, useState } from "react";
import {
  CHAMPS,
  FONCTIONS,
  FormuleInvalide,
  champs,
  compiler,
  evaluer,
  ordonner,
} from "../../lib/gantt/formula";

export type ColonneFormule = { cle: string; expression: string };
export type LigneFormule = { libelle: string; valeurs: Record<string, unknown> };

type Props = {
  lignes: LigneFormule[];
  colonnes?: ColonneFormule[];
  canViewCosts?: boolean;
  onValider: (colonnes: ColonneFormule[]) => void;
  onFermer: () => void;
};

const CHAMPS_UTILES = (canViewCosts: boolean) =>
  CHAMPS.filter((champ) => canViewCosts || !champ.startsWith("cout"));

export function FormulaEditor({
  lignes,
  colonnes = [],
  canViewCosts = false,
  onValider,
  onFermer,
}: Props) {
  const [locales, setLocales] = useState<ColonneFormule[]>(colonnes);
  const [cle, setCle] = useState("");
  const [expression, setExpression] = useState("");
  const [erreur, setErreur] = useState("");
  const cleRef = useRef<HTMLInputElement | null>(null);

  const champsOfferts = useMemo(() => CHAMPS_UTILES(canViewCosts), [canViewCosts]);

  const calcul = useMemo(() => {
    if (locales.length === 0) return { ordre: [] as string[], resultats: [] as number[][], erreur: "" };
    try {
      const arbres = new Map(locales.map((colonne) => [colonne.cle, compiler(colonne.expression)]));
      const references: Record<string, Set<string>> = {};
      for (const [nom, arbre] of arbres) {
        const lues = new Set<string>();
        for (const champ of champs(arbre)) {
          if (!champ.startsWith("col.")) continue;
          const cible = champ.slice(4);
          if (!arbres.has(cible)) throw new FormuleInvalide(`formule ${nom} : colonne ${cible} inconnue`);
          lues.add(cible);
        }
        references[nom] = lues;
      }
      const ordre = ordonner(references);
      const resultats = lignes.map((ligne) => {
        const contexte: Record<string, unknown> = { ...ligne.valeurs };
        return ordre.map((nom) => {
          const valeur = evaluer(arbres.get(nom)!, contexte);
          contexte[`col.${nom}`] = valeur;
          return valeur;
        });
      });
      return { ordre, resultats, erreur: "" };
    } catch (probleme) {
      return {
        ordre: [] as string[],
        resultats: [] as number[][],
        erreur: probleme instanceof FormuleInvalide ? probleme.message : "formule invalide",
      };
    }
  }, [locales, lignes]);

  function ajouter() {
    const nom = cle.trim();
    if (!nom) {
      setErreur("Nommez la colonne calculée.");
      cleRef.current?.focus();
      return;
    }
    if (!/^[A-Za-z0-9_-]{1,48}$/.test(nom)) {
      setErreur("Le nom accepte lettres, chiffres, tiret et souligné.");
      cleRef.current?.focus();
      return;
    }
    if (locales.some((colonne) => colonne.cle === nom)) {
      setErreur(`La colonne ${nom} existe déjà.`);
      cleRef.current?.focus();
      return;
    }
    try {
      const arbre = compiler(expression);
      for (const champ of champs(arbre)) {
        if (champ.startsWith("cout") && !canViewCosts) {
          throw new FormuleInvalide(`formule : champ « ${champ} » réservé à la faculté des coûts`);
        }
      }
    } catch (probleme) {
      setErreur(probleme instanceof FormuleInvalide ? probleme.message : "formule invalide");
      return;
    }
    setErreur("");
    setLocales([...locales, { cle: nom, expression: expression.trim() }]);
    setCle("");
    setExpression("");
  }

  return (
    <section className="gantt-formules" aria-label="Colonnes calculées">
      <h4>Colonnes calculées</h4>
      <p className="gantt-formules-aide">
        Champs disponibles : {champsOfferts.join(", ")} et <code>prop.&lt;clé&gt;</code>. Fonctions
        acceptées : {Object.keys(FONCTIONS).join(", ")}. Une valeur absente ne devient jamais zéro.
      </p>

      {locales.length === 0 ? (
        <p className="gantt-formules-vide">Aucune colonne calculée.</p>
      ) : (
        <table className="gantt-formules-table">
          <caption>Expressions et résultats sur les lignes affichées</caption>
          <thead>
            <tr>
              <th scope="col">Colonne</th>
              <th scope="col">Expression</th>
              {locales.map((colonne) => (
                <th key={colonne.cle} scope="col">
                  {colonne.cle}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {lignes.map((ligne, rang) => (
              <tr key={ligne.libelle}>
                <th scope="row">{ligne.libelle}</th>
                <td className="gantt-formules-expression">
                  {locales.map((colonne) => colonne.expression).join(" · ")}
                </td>
                {locales.map((colonne, position) => {
                  const index = calcul.ordre.indexOf(colonne.cle);
                  const valeur =
                    calcul.resultats.length > 0 && index >= 0
                      ? calcul.resultats[rang]?.[index]
                      : null;
                  return (
                    <td key={`${ligne.libelle}-${colonne.cle}`}>
                      {valeur === null || valeur === undefined
                        ? "—"
                        : Number.isInteger(valeur)
                          ? valeur
                          : valeur.toFixed(2).replace(".", ",")}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      )}

      {calcul.erreur && (
        <p className="gantt-formules-erreur" role="alert">
          {calcul.erreur}
        </p>
      )}

      <fieldset className="gantt-formules-ajout">
        <legend>Ajouter une colonne calculée</legend>
        <label>
          Nom de la colonne
          <input ref={cleRef} value={cle} maxLength={48} onChange={(event) => setCle(event.target.value)} />
        </label>
        <label>
          Expression
          <input
            value={expression}
            maxLength={500}
            placeholder="jours * charge / 100"
            onChange={(event) => setExpression(event.target.value)}
          />
        </label>
        <button type="button" className="button secondary sm" onClick={ajouter}>
          Ajouter
        </button>
      </fieldset>

      {erreur && (
        <p className="gantt-formules-erreur" role="alert">
          {erreur}
        </p>
      )}

      <div className="gantt-formules-actions">
        <button type="button" className="button primary sm" onClick={() => onValider(locales)}>
          Enregistrer les colonnes
        </button>
        <button type="button" className="button secondary sm" onClick={onFermer}>
          Fermer
        </button>
      </div>
    </section>
  );
}
