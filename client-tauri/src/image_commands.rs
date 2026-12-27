//! Commandes Tauri des images PNG téléchargées depuis le Bureau.
//!
//! Le bouton « Télécharger le PNG » n'ouvrait aucune fenêtre « Enregistrer
//! sous » : le navigateur ne peut pas choisir seul un emplacement sur le
//! poste. Cette commande reprend le geste natif des fichiers `.gan` : elle
//! valide l'image reçue en base64, demande le dossier de destination au
//! système, puis écrit exactement les octets du PNG par remplacement atomique
//! dans le dossier choisi.
//!
//! Quatre règles :
//!
//! * le contenu est borné à 20 Mio après décodage, et la longueur base64 est
//!   vérifiée avant tout décodage ;
//! * seules les images PNG plausibles sont acceptées : signature, bloc IHDR
//!   d'en-tête et dimensions comprises entre 1 et 2048 pixels ;
//! * le nom proposé au dialogue est un nom de fichier seul, jamais un chemin,
//!   terminé par `.png` et débarrassé des caractères interdits ;
//! * le chemin rendu par le dialogue fait foi : l'extension `.png` est exigée,
//!   jamais ajoutée après coup, pour ne pas écraser un autre fichier sans accord ;
//! * une annulation du dialogue renvoie `false` sans rien écrire.
//!
//! Ce module ne compile aucune interface : il valide, dialogue, puis écrit.
//!
//! Le dialogue est rattaché explicitement à la fenêtre web qui a appelé la
//! commande, et il s'exécute avec l'écriture sur un fil bloquant dédié : lancé
//! sur le fil de l'interface, il gardait la page sur « Enregistrement… » sans
//! jamais rendre la main, en particulier depuis une iframe Conversations.
use std::borrow::Cow;
use std::path::{Path, PathBuf};

use base64::engine::general_purpose::STANDARD;
use base64::Engine as _;
use tauri_plugin_dialog::DialogExt;

use crate::gantt_files;

/// Taille maximale du PNG décodé reçu de l'interface.
const LIMITE_PNG: usize = 20 * 1024 * 1024;
/// Longueur base64 maximale correspondante, marge de remplissage comprise.
const LIMITE_BASE64: usize = LIMITE_PNG.div_ceil(3) * 4 + 4;
/// Plus grande dimension acceptée pour une image du Bureau.
const DIMENSION_MAX: u32 = 2048;
/// Signature d'un fichier PNG.
const SIGNATURE_PNG: [u8; 8] = [0x89, b'P', b'N', b'G', 0x0D, 0x0A, 0x1A, 0x0A];

/// Décode le base64 reçu après avoir borné sa longueur et la taille du PNG.
pub fn decoder_png(contenu: &str) -> Result<Vec<u8>, String> {
    if contenu.trim().is_empty() {
        return Err("L'image PNG est vide : relancez le téléchargement.".to_string());
    }
    if contenu.len() > LIMITE_BASE64 {
        return Err("L'image PNG dépasse 20 Mio : téléchargez une image plus petite.".to_string());
    }
    let a_des_espaces = contenu.bytes().any(|octet| octet.is_ascii_whitespace());
    let trame: Cow<'_, [u8]> = if a_des_espaces {
        Cow::Owned(
            contenu
                .bytes()
                .filter(|octet| !octet.is_ascii_whitespace())
                .collect(),
        )
    } else {
        Cow::Borrowed(contenu.as_bytes())
    };
    if trame.is_empty() || trame.len() % 4 != 0 {
        return Err("L'image PNG reçue est illisible : relancez le téléchargement.".to_string());
    }
    let octets = STANDARD
        .decode(trame.as_ref())
        .map_err(|_| "L'image PNG reçue est illisible : relancez le téléchargement.".to_string())?;
    if octets.is_empty() {
        return Err("L'image PNG est vide : relancez le téléchargement.".to_string());
    }
    if octets.len() > LIMITE_PNG {
        return Err("L'image PNG dépasse 20 Mio : téléchargez une image plus petite.".to_string());
    }
    valider_png(&octets)?;
    Ok(octets)
}

/// Vérifie la signature PNG, le bloc IHDR et des dimensions plausibles.
pub fn valider_png(octets: &[u8]) -> Result<(), String> {
    let illisible =
        || "Ce contenu n'est pas une image PNG valide : relancez le téléchargement.".to_string();
    if octets.len() < 8 + 4 + 4 + 13 + 4 {
        return Err(illisible());
    }
    if octets[..8] != SIGNATURE_PNG {
        return Err(illisible());
    }
    let longueur = u32::from_be_bytes(octets[8..12].try_into().expect("quatre octets"));
    if longueur != 13 || &octets[12..16] != b"IHDR" {
        return Err(illisible());
    }
    let largeur = u32::from_be_bytes(octets[16..20].try_into().expect("quatre octets"));
    let hauteur = u32::from_be_bytes(octets[20..24].try_into().expect("quatre octets"));
    if largeur == 0 || hauteur == 0 {
        return Err(illisible());
    }
    if largeur > DIMENSION_MAX || hauteur > DIMENSION_MAX {
        return Err(
            "L'image PNG dépasse 2048 pixels de côté : téléchargez une image plus petite."
                .to_string(),
        );
    }
    let profondeur = octets[24];
    let couleur = octets[25];
    let profondeur_valide = matches!(profondeur, 1 | 2 | 4 | 8 | 16);
    let couleur_valide = matches!(couleur, 0 | 2 | 3 | 4 | 6);
    let compression_filtre_entrelacement = octets[26] == 0 && octets[27] == 0 && octets[28] <= 1;
    if !profondeur_valide || !couleur_valide || !compression_filtre_entrelacement {
        return Err(illisible());
    }
    Ok(())
}

/// Nom de fichier proposé au dialogue : un nom seul, terminé par `.png`.
pub fn nom_propose(nom: &str) -> String {
    // Les deux séparateurs sont retirés quelle que soit la plateforme : un nom
    // venu du navigateur peut porter des `\` même sur Linux.
    let nom = nom.rsplit(['/', '\\']).next().unwrap_or("");
    let nom: String = nom
        .chars()
        .filter(|caractere| {
            !caractere.is_control() && !matches!(caractere, '<' | '>' | ':' | '"' | '|' | '?' | '*')
        })
        .collect();
    let nom = nom.trim_matches(|caractere| caractere == ' ' || caractere == '.');
    if nom.is_empty() {
        return "image.png".to_string();
    }
    let octets = nom.as_bytes();
    if octets.len() >= 4 && octets[octets.len() - 4..].eq_ignore_ascii_case(b".png") {
        nom.to_string()
    } else {
        format!("{nom}.png")
    }
}

/// Chemin final : l'extension `.png` doit déjà être celle rendue par le dialogue.
pub fn chemin_png(chemin: &Path) -> Result<PathBuf, String> {
    match chemin.extension().and_then(|ext| ext.to_str()) {
        Some(ext) if ext.eq_ignore_ascii_case("png") => Ok(chemin.to_path_buf()),
        _ => {
            Err("Ajoutez l'extension .png au nom du fichier pour enregistrer l'image.".to_string())
        }
    }
}

/// Écrit le PNG exact par remplacement atomique, sans conserver de copie `.avant`.
pub fn ecrire_png(chemin: &Path, octets: &[u8]) -> Result<(), String> {
    valider_png(octets)?;
    gantt_files::enregistrer(chemin, octets, false).map_err(|refus| match refus.code {
        "contenu_vide" => "L'image PNG est vide : relancez le téléchargement.".to_string(),
        "ecriture_refusee" => "Impossible d'écrire l'image dans ce dossier. Vérifiez les droits ou choisissez un autre emplacement.".to_string(),
        "remplacement_refuse" => "Impossible de remplacer l'image. Le fichier précédent est conservé.".to_string(),
        "chemin_sans_dossier" => "Choisissez un dossier accessible depuis ce poste.".to_string(),
        _ => refus.message,
    })
}

/// Termine l'enregistrement une fois le dialogue fermé ; `None` = annulation.
pub fn enregistrer_destination(
    destination: Option<PathBuf>,
    octets: &[u8],
) -> Result<bool, String> {
    let Some(destination) = destination else {
        return Ok(false);
    };
    let chemin = chemin_png(&destination)?;
    ecrire_png(&chemin, octets)?;
    Ok(true)
}

/// Demande le dossier de destination puis enregistre le PNG reçu en base64.
#[tauri::command]
pub async fn image_enregistrer_png(
    fenetre: tauri::WebviewWindow,
    contenu: String,
    nom: String,
) -> Result<bool, String> {
    let octets = decoder_png(&contenu)?;
    let nom = nom_propose(&nom);
    // Le dialogue et l'écriture bloquent : les isoler du fil de l'interface,
    // sinon la commande ne rend jamais la main à la page appelante.
    let tache = tauri::async_runtime::spawn_blocking(move || {
        let choisi = fenetre
            .dialog()
            .file()
            .set_parent(&fenetre)
            .add_filter("Image PNG", &["png"])
            .set_file_name(nom)
            .set_title("Enregistrer l'image PNG")
            .blocking_save_file();
        let Some(choisi) = choisi else {
            return Ok(false);
        };
        let destination = choisi
            .into_path()
            .map_err(|_| "Choisissez un dossier accessible depuis ce poste.".to_string())?;
        enregistrer_destination(Some(destination), &octets)
    });
    tache
        .await
        .map_err(|erreur| format!("L'image n'a pas pu être enregistrée : {erreur}"))?
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Construit un PNG minimal : signature et bloc IHDR cohérent.
    fn png(largeur: u32, hauteur: u32) -> Vec<u8> {
        let mut octets = Vec::new();
        octets.extend_from_slice(&SIGNATURE_PNG);
        octets.extend_from_slice(&13u32.to_be_bytes());
        octets.extend_from_slice(b"IHDR");
        octets.extend_from_slice(&largeur.to_be_bytes());
        octets.extend_from_slice(&hauteur.to_be_bytes());
        octets.extend_from_slice(&[8, 6, 0, 0, 0]);
        octets.extend_from_slice(&[0, 0, 0, 0]);
        octets
    }

    fn dossier_essai(nom: &str) -> PathBuf {
        let dossier = std::env::temp_dir().join(nom);
        let _ = std::fs::remove_dir_all(&dossier);
        std::fs::create_dir_all(&dossier).expect("dossier d'essai");
        dossier
    }

    #[test]
    fn une_image_png_valide_est_decodee() {
        let octets = png(32, 16);
        let encode = STANDARD.encode(&octets);
        assert_eq!(decoder_png(&encode).expect("décodage"), octets);
        assert_eq!(
            decoder_png(&format!(" {}\n", encode)).expect("espaces"),
            octets
        );
    }

    #[test]
    fn un_contenu_invalide_ou_trop_gros_est_refuse_avant_ecriture() {
        assert!(decoder_png("").unwrap_err().contains("vide"));
        assert!(decoder_png("pas du base64 !")
            .unwrap_err()
            .contains("illisible"));
        let faux = STANDARD.encode(b"pas un png du tout, vraiment pas");
        assert!(decoder_png(&faux).unwrap_err().contains("PNG valide"));
        assert!(valider_png(&png(0, 10)).is_err());
        assert!(valider_png(&png(2049, 10)).unwrap_err().contains("2048"));
        assert!(valider_png(&png(2048, 2048)).is_ok());
        assert!(valider_png(&png(10, 10)[..20]).is_err());
        assert!(valider_png(&{
            let mut octets = png(10, 10);
            octets[1] = b'X';
            octets
        })
        .is_err());
        let trop = "A".repeat(LIMITE_BASE64 + 4);
        assert!(decoder_png(&trop).unwrap_err().contains("20 Mio"));
    }

    #[test]
    fn le_nom_propose_reste_un_nom_de_fichier_termine_par_png() {
        assert_eq!(nom_propose("Capture écran"), "Capture écran.png");
        assert_eq!(nom_propose("Capture.PNG"), "Capture.PNG");
        assert_eq!(nom_propose("..\\..\\secret.png"), "secret.png");
        assert_eq!(nom_propose("../../secret.png"), "secret.png");
        assert_eq!(nom_propose("C:\\Temp\\vue.png"), "vue.png");
        assert_eq!(nom_propose("/tmp/vue.PNG"), "vue.PNG");
        assert_eq!(nom_propose(""), "image.png");
        assert_eq!(nom_propose("   "), "image.png");
        assert_eq!(nom_propose(".."), "image.png");
        assert_eq!(nom_propose("vue\u{7}<1>?.png"), "vue1.png");
        assert_eq!(nom_propose("vue."), "vue.png");
    }

    #[test]
    fn le_chemin_final_exige_l_extension_png() {
        assert_eq!(
            chemin_png(Path::new("C:\\Temp\\vue.png")).unwrap(),
            PathBuf::from("C:\\Temp\\vue.png")
        );
        assert_eq!(
            chemin_png(Path::new("C:\\Temp\\vue.PNG")).unwrap(),
            PathBuf::from("C:\\Temp\\vue.PNG")
        );
        assert!(chemin_png(Path::new("C:\\Temp\\vue"))
            .unwrap_err()
            .contains(".png"));
        assert!(chemin_png(Path::new("C:\\Temp\\vue.jpg"))
            .unwrap_err()
            .contains(".png"));
    }

    #[test]
    fn un_chemin_sans_extension_png_n_ecrase_aucun_fichier() {
        let dossier = dossier_essai("kiara-image-sans-extension");
        let autre = dossier.join("vue.jpg");
        std::fs::write(&autre, b"photo existante").expect("fichier voisin");
        let refuse = enregistrer_destination(Some(dossier.join("vue")), &png(4, 4)).unwrap_err();
        assert!(refuse.contains(".png"));
        assert!(!dossier.join("vue.png").exists());
        assert_eq!(std::fs::read(&autre).expect("relu"), b"photo existante");
        let _ = std::fs::remove_dir_all(&dossier);
    }

    #[test]
    fn l_enregistrement_remplace_sans_copie_avant() {
        let dossier = dossier_essai("kiara-image-remplacement");
        let chemin = dossier.join("vue.png");
        let ancien = png(4, 4);
        let nouveau = png(8, 8);
        ecrire_png(&chemin, &ancien).expect("premier enregistrement");
        ecrire_png(&chemin, &nouveau).expect("remplacement");
        assert_eq!(std::fs::read(&chemin).expect("relecture"), nouveau);
        assert!(!dossier.join("vue.png.avant").exists());
        assert!(!dossier.join("vue.avant").exists());
        let _ = std::fs::remove_dir_all(&dossier);
    }

    #[test]
    fn une_annulation_n_ecrit_rien() {
        let dossier = dossier_essai("kiara-image-annulation");
        let chemin = dossier.join("annulee.png");
        assert_eq!(enregistrer_destination(None, &png(4, 4)), Ok(false));
        assert!(!chemin.exists());
        let _ = std::fs::remove_dir_all(&dossier);
    }

    #[test]
    fn un_dossier_absent_est_refuse_avec_un_message_lisible() {
        let dossier = dossier_essai("kiara-image-refus").join("inexistant");
        let chemin = dossier.join("vue.png");
        let refuse = ecrire_png(&chemin, &png(4, 4)).unwrap_err();
        assert!(refuse.contains("Impossible d'écrire l'image"));
        assert!(!refuse.contains("os error"));
        assert!(!chemin.exists());
        let _ = std::fs::remove_dir_all(dossier.parent().unwrap());
    }
}
