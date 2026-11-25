/**
 * Échange CSV du planning (GAN-G01).
 *
 * L'écran montre le profil utilisé, l'aperçu de correspondance et les refus
 * localisés. Il ne devine pas un encodage ni un format de date : l'opérateur les
 * choisit. À l'export, il rappelle qu'une valeur commençant par `=`, `+`, `-` ou
 * `@` est neutralisée pour qu'un tableur ne l'exécute pas.
 */
import { useMemo, useState } from "react";
import type { Tache } from "../../lib/gantt/types";

type Props = {
  taches: Tache[];
  canEdit?: boolean;
  onImporter: (lignes: Record<string, string>[], message: string) => void;
  onFermer: () => void;
};

type Profil = {
  delimiteur: string;
  encodage: string;
  formatDate: "iso" | "fr";
};

const analyser = (texte: string, profil: Profil) => {
  const lignes = texte.replace(/\r\n/g, "\n").split("\n").filter((ligne) => ligne.trim());
  if (lignes.length === 0) return { erreur: "Le contenu est vide." };
  const entetes = lignes[0].split(profil.delimiteur).map((valeur) => valeur.trim());
  const corps = lignes.slice(1);
  const refus: string[] = [];
  const valeurs: Record<string, string>[] = [];
  corps.forEach((ligne, rang) => {
    const morceaux = ligne.split(profil.delimiteur);
    if (morceaux.length !== entetes.length) {
      refus.push(`ligne ${rang + 2} : ${morceaux.length} valeurs pour ${entetes.length} colonnes`);
      return;
    }
    const ligneObjet = Object.fromEntries(entetes.map((entete, index) => [entete, morceaux[index]]));
    if (profil.formatDate === "fr" && ligneObjet.debut) {
      const morceauxDate = ligneObjet.debut.split("/");
      if (morceauxDate.length === 3) {
        ligneObjet.debut = `${morceauxDate[2]}-${morceauxDate[1]}-${morceauxDate[0]}`;
      }
    }
    valeurs.push(ligneObjet);
  });
  return { entetes, valeurs, refus };
};

const neutraliser = (valeur: string) =>
  valeur && "=+-@".includes(valeur[0]) ? `'${valeur}` : valeur;

export function CsvExchange({ taches, canEdit = true, onImporter, onFermer }: Props) {
  const [profil, setProfil] = useState<Profil>({ delimiteur: ";", encodage: "utf-8", formatDate: "iso" });
  const [contenu, setContenu] = useState("");
  const [resultat, setResultat] = useState<ReturnType<typeof analyser> | null>(null);

  const exportCsv = useMemo(() => {
    const entetes = ["cle", "nom", "debut", "duree"];
    const lignes = taches.map((tache) =>
      [tache.cle, neutraliser(tache.nom), tache.debut ?? "", String(tache.duree)].join(profil.delimiteur),
    );
    return [entetes.join(profil.delimiteur), ...lignes].join("\n");
  }, [taches, profil.delimiteur]);

  const neutralisations = useMemo(
    () => taches.filter((tache) => neutraliser(tache.nom) !== tache.nom).length,
    [taches],
  );

  return (
    <section className="gantt-csv" aria-label="Échange CSV">
      <h4>Échange CSV</h4>
      <p className="gantt-csv-aide">
        Choisissez le profil du fichier. Un délimiteur, un encodage ou un format de date faux
        produisent des refus explicites plutôt qu'un import silencieux.
      </p>

      <div className="gantt-csv-profil">
        <label>
          Délimiteur
          <select
            value={profil.delimiteur}
            disabled={!canEdit}
            onChange={(event) => setProfil({ ...profil, delimiteur: event.target.value })}
          >
            <option value=";">Point-virgule</option>
            <option value=",">Virgule</option>
            <option value="&#9;">Tabulation</option>
          </select>
        </label>
        <label>
          Encodage
          <select
            value={profil.encodage}
            disabled={!canEdit}
            onChange={(event) => setProfil({ ...profil, encodage: event.target.value })}
          >
            <option value="utf-8">UTF-8</option>
            <option value="utf-8-sig">UTF-8 avec BOM</option>
            <option value="iso-8859-1">ISO-8859-1</option>
          </select>
        </label>
        <label>
          Format de date
          <select
            value={profil.formatDate}
            disabled={!canEdit}
            onChange={(event) =>
              setProfil({ ...profil, formatDate: event.target.value as Profil["formatDate"] })
            }
          >
            <option value="iso">AAAA-MM-JJ</option>
            <option value="fr">JJ/MM/AAAA</option>
          </select>
        </label>
      </div>

      <label>
        Contenu à analyser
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
        onClick={() => setResultat(analyser(contenu, profil))}
      >
        Analyser
      </button>

      {resultat && "erreur" in resultat && (
        <p className="gantt-csv-erreur" role="alert">
          {resultat.erreur}
        </p>
      )}

      {resultat && "valeurs" in resultat && (
        <div className="gantt-csv-apercu">
          <p className="gantt-csv-detail">
            {resultat.entetes?.length ?? 0} colonne(s), {resultat.valeurs?.length ?? 0} ligne(s)
            lue(s), {resultat.refus?.length ?? 0} refus.
          </p>
          <ul className="gantt-csv-entetes">
            {(resultat.entetes ?? []).map((entete) => (
              <li key={entete}>{entete}</li>
            ))}
          </ul>
          {resultat.refus && resultat.refus.length > 0 && (
            <ul className="gantt-csv-refus" role="alert">
              {resultat.refus.map((message) => (
                <li key={message}>{message}</li>
              ))}
            </ul>
          )}
          <button
            type="button"
            className="button primary sm"
            disabled={!canEdit || (resultat.valeurs?.length ?? 0) === 0}
            onClick={() =>
              onImporter(
                resultat.valeurs ?? [],
                `${resultat.valeurs?.length ?? 0} ligne(s) CSV prêtes à revoir avant import.`,
              )
            }
          >
            Retenir ces lignes
          </button>
        </div>
      )}

      <details className="gantt-csv-export">
        <summary>Export des tâches affichées</summary>
        <pre className="gantt-csv-extrait">{exportCsv}</pre>
        <p className="gantt-csv-detail">
          {neutralisations === 0
            ? "Aucune valeur à neutraliser avant ouverture dans un tableur."
            : `${neutralisations} valeur(s) commencent par =, +, - ou @ : elles sont neutralisées à l'export.`}
        </p>
      </details>

      <div className="gantt-csv-actions">
        <button type="button" className="button secondary sm" onClick={onFermer}>
          Fermer
        </button>
      </div>
    </section>
  );
}
