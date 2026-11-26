//! Commandes Tauri des fichiers `.gan` (GAN-E12, G10).
//!
//! Le client bureau ouvre et enregistre un `.gan` par les dialogues du système.
//! Les dialogues déterminent le chemin au moment du geste. Le navigateur
//! fournit le contenu à écrire et un nom de fichier proposé.
use std::io::Read;
use std::path::Path;

use serde::Serialize;
use tauri_plugin_dialog::DialogExt;

use crate::gantt_files;

const LIMITE_GAN: usize = 8 * 1024 * 1024;

#[derive(Debug, Serialize)]
pub struct FichierChoisi {
    pub nom: String,
    pub taille: u64,
    pub contenu: Vec<u8>,
}

fn extension_gan(chemin: &Path) -> bool {
    chemin.extension().and_then(|ext| ext.to_str())
        .is_some_and(|ext| ext.eq_ignore_ascii_case("gan"))
}

/// Lit le chemin sélectionné dans le dialogue, avec une taille bornée.
pub fn fichier_choisi(chemin: &Path) -> Result<FichierChoisi, String> {
    if !extension_gan(chemin) {
        return Err("Choisissez un fichier GanttProject au format .gan.".to_string());
    }
    let refuse = || "Le fichier choisi ne peut pas être relu. Vérifiez le partage ou les droits.".to_string();
    let fichier = std::fs::File::open(chemin).map_err(|_| refuse())?;
    let mut contenu = Vec::new();
    fichier.take((LIMITE_GAN + 1) as u64).read_to_end(&mut contenu).map_err(|_| refuse())?;
    if contenu.is_empty() || contenu.len() > LIMITE_GAN {
        return Err("Choisissez un fichier .gan non vide de 8 Mio maximum.".to_string());
    }
    let nom = chemin
        .file_name()
        .map(|nom| nom.to_string_lossy().into_owned())
        .ok_or_else(|| "Choisissez un fichier GanttProject au format .gan.".to_string())?;
    Ok(FichierChoisi { nom, taille: contenu.len() as u64, contenu })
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

/// Demande le dossier de destination au système avant d'écrire.
#[tauri::command]
pub async fn gantt_enregistrer_fichier(
    app: tauri::AppHandle, nom: String, contenu: Vec<u8>,
) -> Result<bool, String> {
    if contenu.is_empty() || contenu.len() > LIMITE_GAN {
        return Err("L’export .gan doit faire entre 1 octet et 8 Mio.".to_string());
    }
    let nom = Path::new(&nom).file_name().and_then(|valeur| valeur.to_str()).unwrap_or("planning.gan");
    let choisi = app.dialog().file().add_filter("GanttProject", &["gan"])
        .set_file_name(nom).set_title("Enregistrer le planning GanttProject")
        .blocking_save_file();
    let Some(choisi) = choisi else { return Ok(false) };
    let chemin = choisi.into_path().map_err(|_| "Choisissez un dossier accessible depuis ce poste.".to_string())?;
    if !extension_gan(&chemin) {
        return Err("Ajoutez l’extension .gan au nom du fichier.".to_string());
    }
    enregistrer(&chemin, &contenu)?;
    Ok(true)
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
        assert_eq!(choisi.contenu, std::fs::read(&chemin).expect("contenu"));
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
