//! Commandes Tauri des fichiers `.gan` (GAN-E12, G10).
//!
//! Le client bureau ouvre et enregistre un `.gan` par les dialogues du système.
//! Deux commandes suffisent, et `agent/web/src/lib/gantt/files.ts` les appelle
//! déjà par leur nom : `gantt_choisir_fichier` rend nom, taille et chemin du
//! fichier choisi, `gantt_enregistrer_fichier` écrit un export au chemin choisi.
//!
//! Les décisions restent dans `gantt_files` : ces commandes traduisent un chemin
//! en réponse d'écran, et un refus garde son message. Elles ne décident ni du
//! contenu, ni des droits, et n'écrivent jamais hors du chemin reçu.
use std::path::Path;

use serde::Serialize;
use tauri_plugin_dialog::DialogExt;

use crate::gantt_files;

/// Fichier choisi, tel que l'écran l'attend.
#[derive(Debug, Serialize)]
pub struct FichierChoisi {
    pub nom: String,
    pub taille: u64,
    pub chemin: String,
}

/// Décrit un chemin déjà choisi ; refuse un fichier illisible ou sans nom.
pub fn fichier_choisi(chemin: &Path) -> Result<FichierChoisi, String> {
    let taille = std::fs::metadata(chemin)
        .map_err(|_| {
            "Le fichier choisi ne peut pas être relu : vérifiez le partage ou les droits.".to_string()
        })?
        .len();
    let nom = chemin
        .file_name()
        .map(|nom| nom.to_string_lossy().into_owned())
        .ok_or_else(|| "Choisissez un fichier GanttProject au format .gan.".to_string())?;
    Ok(FichierChoisi { nom, taille, chemin: chemin.to_string_lossy().into_owned() })
}

/// Écrit un export en gardant la version précédente sous `.gan.avant`.
pub fn enregistrer(chemin: &Path, contenu: &[u8]) -> Result<(), String> {
    gantt_files::enregistrer(chemin, contenu, true).map_err(|refus| refus.message)
}

/// Ouvre le dialogue natif ; `None` quand l'utilisateur ferme sans choisir.
#[tauri::command]
pub async fn gantt_choisir_fichier(app: tauri::AppHandle) -> Result<Option<FichierChoisi>, String> {
    let choisi = app
        .dialog()
        .file()
        .add_filter("GanttProject", &["gan"])
        .set_title("Choisir un planning GanttProject")
        .blocking_pick_file();
    let Some(choisi) = choisi else { return Ok(None) };
    let chemin = choisi
        .into_path()
        .map_err(|_| "Ce fichier n'est pas un fichier local.".to_string())?;
    fichier_choisi(&chemin).map(Some)
}

/// Enregistre un export au chemin choisi par l'écran.
#[tauri::command]
pub async fn gantt_enregistrer_fichier(chemin: String, contenu: Vec<u8>) -> Result<(), String> {
    enregistrer(Path::new(&chemin), &contenu)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::path::PathBuf;

    fn dossier_essai(nom: &str) -> PathBuf {
        let dossier = std::env::temp_dir().join(nom);
        let _ = std::fs::remove_dir_all(&dossier);
        std::fs::create_dir_all(&dossier).expect("dossier d'essai");
        dossier
    }

    #[test]
    fn un_fichier_choisi_donne_nom_taille_et_chemin() {
        let dossier = dossier_essai("kiara-commande-choix");
        let chemin = dossier.join("planning été.gan");
        std::fs::write(&chemin, b"<project/>").expect("écriture");
        let choisi = fichier_choisi(&chemin).expect("description");
        assert_eq!(choisi.nom, "planning été.gan");
        assert_eq!(choisi.taille, 10);
        assert_eq!(choisi.chemin, chemin.to_string_lossy());
        let _ = std::fs::remove_dir_all(&dossier);
    }

    #[test]
    fn un_fichier_absent_est_refuse_avec_un_message_clair() {
        let dossier = dossier_essai("kiara-commande-absent");
        let refuse = fichier_choisi(&dossier.join("disparu.gan")).unwrap_err();
        assert!(refuse.contains("ne peut pas être relu"));
        assert!(!refuse.contains("os error"));
        let _ = std::fs::remove_dir_all(&dossier);
    }

    #[test]
    fn un_export_s_ecrit_et_garde_la_version_precedente() {
        let dossier = dossier_essai("kiara-commande-export");
        let chemin = dossier.join("planning.gan");
        enregistrer(&chemin, b"premier").expect("premier export");
        enregistrer(&chemin, b"second").expect("second export");
        assert_eq!(std::fs::read(&chemin).expect("relecture"), b"second");
        assert_eq!(std::fs::read(dossier.join("planning.gan.avant")).expect("copie"), b"premier");
        let _ = std::fs::remove_dir_all(&dossier);
    }

    #[test]
    fn un_export_vide_est_refuse() {
        let dossier = dossier_essai("kiara-commande-vide");
        let refuse = enregistrer(&dossier.join("planning.gan"), b"").unwrap_err();
        assert!(refuse.contains("contenu vide"));
        assert!(!dossier.join("planning.gan").exists());
        let _ = std::fs::remove_dir_all(&dossier);
    }
}
