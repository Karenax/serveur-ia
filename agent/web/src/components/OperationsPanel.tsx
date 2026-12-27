import { useEffect, useState } from "react";
import { api, type OperationsState } from "../lib/api";
import { userError } from "../lib/userErrors";
import "../progressive-options.css";

export function OperationsPanel() {
  const [data, setData] = useState<OperationsState | null>(null);
  const [loadError, setLoadError] = useState("");
  const [verificationError, setVerificationError] = useState("");
  const [busy, setBusy] = useState(false);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let disposed = false;
    api.operations().then(state => {
      if (disposed) return;
      setData(state);
      setLoadError("");
    }).catch(error => {
      if (!disposed) setLoadError(userError(error, "L’état des opérations n’est pas disponible. Réessayez."));
    });
    return () => {disposed = true;};
  }, [attempt]);

  async function verifyBackup() {
    setBusy(true);
    setVerificationError("");
    try {
      await api.verifyBackup();
    } catch (error) {
      setVerificationError(userError(error, "La vérification de la sauvegarde n’a pas abouti. Réessayez."));
    } finally {
      setAttempt(n => n + 1);
      setBusy(false);
    }
  }

  return <section className="card" aria-label="Sauvegarde du service Projets">
    <h2>Sauvegarde du service Projets</h2>
    {verificationError && <p role="alert">{verificationError}</p>}
    {loadError && <p role="alert">{loadError}</p>}
    {data && <>
      {data.disk_low&&<p role="alert">Espace disque faible : {(data.disk_free_bytes / 1024**3).toFixed(1)} Go disponibles.</p>}
      {!data.disk_low&&data.disk_warning&&<p role="status">Espace disque à surveiller : {(data.disk_free_bytes / 1024**3).toFixed(1)} Go disponibles. Prévoir de la place avant une longue capture ou une sauvegarde.</p>}
      <p>Dernière sauvegarde du service Projets : {data.backup?.created_at ? new Date(data.backup.created_at).toLocaleString("fr-FR") : "Aucune enregistrée"}</p>
      <p>{data.backup?.status === "verification_failed" ? "La dernière vérification a échoué" :
        data.backup?.verified_at ? `Vérifiée le ${new Date(data.backup.verified_at).toLocaleString("fr-FR")}` : "Vérification à effectuer"}</p>
      <button className="button secondary" disabled={busy || !data.backup?.directory} onClick={verifyBackup}>
        {busy ? "Vérification…" : "Vérifier la dernière sauvegarde"}
      </button>
      <p>Cette sauvegarde couvre le service Projets. Dans la console d’administration de Kiara, la rubrique « Sauvegardes » gère les archives globales chiffrées, leur copie secondaire et les restaurations. Les brouillons non synchronisés restent sur leur appareil. La vérification ne remplace pas un essai de restauration.</p>
      <details className="progressive-options"><summary>Espace disque et sauvegardes de migration</summary>
        <p>Espace libre : {(data.disk_free_bytes / 1024**3).toFixed(1)} Go</p>
        <p>{data.migration_backups.count} sauvegarde(s) de migration · {(data.migration_backups.bytes / 1024**2).toFixed(1)} Mo</p>
      </details>
    </>}
    <button className="button secondary" onClick={() => setAttempt(n => n + 1)}>Actualiser l’état</button>
  </section>;
}
