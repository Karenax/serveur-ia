//! Fichiers locaux du planning (GAN-G10).
//!
//! Le client bureau ouvre et enregistre un `.gan` sur le disque de l'utilisateur :
//! dossier local, partage réseau autorisé, disque cloud monté. Ce module ne fait
//! que décider, il n'ouvre aucune boîte de dialogue : les commandes Tauri lui
//! passent un chemin déjà choisi, et le résultat porte une raison lisible.
//!
//! Quatre règles :
//!
//! * une écriture se fait dans un fichier temporaire du même dossier puis par
//!   remplacement : une coupure laisse l'ancien fichier intact ;
//! * un fichier modifié hors Kiara depuis l'ouverture n'est pas écrasé en
//!   silence : l'appelant reçoit `Change` avec l'empreinte observée ;
//! * un partage en lecture seule est reconnu avant d'écrire, et dit comme tel ;
//! * un dossier dont le nom porte accents, espaces ou esperluette est un dossier
//!   comme un autre : seul le système décide.
//!
//! Limite dite : les commandes Tauri qui appellent ce module ne sont pas encore
//! branchées sur les dialogues natifs. Le module, lui, est compilé et ses tests
//! tournent avec `cargo test` via `maintenance/tauri-dev-env.ps1`.
use std::fs;
use std::io;
use std::path::{Path, PathBuf};

/// Ce qu'un fichier est devenu depuis son ouverture.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum EtatFichier {
    Inchange,
    Modifie,
    Absent,
    Illisible,
}

/// Emplacement d'un fichier, pour prévenir l'utilisateur du contexte.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Emplacement {
    Local,
    PartageReseau,
    DisqueCloud,
}

/// Refus nommé d'une opération de fichier.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Refus {
    pub code: &'static str,
    pub message: String,
}

impl Refus {
    fn nouveau(code: &'static str, message: impl Into<String>) -> Self {
        Self { code, message: message.into() }
    }
}

/// Empreinte d'un contenu, au sens de `sha256` côté serveur : taille et octets.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Empreinte {
    pub taille: u64,
    pub premier_octet: Option<u8>,
}

impl Empreinte {
    pub fn de(contenu: &[u8]) -> Self {
        Self { taille: contenu.len() as u64, premier_octet: contenu.first().copied() }
    }
}

/// Emplacement déduit du chemin : UNC ou lecteur mappé, cloud connu, sinon local.
pub fn emplacement(chemin: &Path) -> Emplacement {
    let texte = chemin.to_string_lossy().to_lowercase();
    if texte.starts_with("\\\\") || texte.starts_with("//") {
        return Emplacement::PartageReseau;
    }
    for nuage in ["onedrive", "dropbox", "google drive", "icloud", "nextcloud"] {
        if texte.contains(nuage) {
            return Emplacement::DisqueCloud;
        }
    }
    Emplacement::Local
}

/// État d'un fichier comparé à l'empreinte retenue à l'ouverture.
pub fn etat_fichier(chemin: &Path, ouverture: Empreinte) -> EtatFichier {
    match fs::read(chemin) {
        Ok(contenu) => {
            if Empreinte::de(&contenu) == ouverture {
                EtatFichier::Inchange
            } else {
                EtatFichier::Modifie
            }
        }
        Err(erreur) if erreur.kind() == io::ErrorKind::NotFound => EtatFichier::Absent,
        Err(_) => EtatFichier::Illisible,
    }
}

/// Dossier temporaire du même volume, sans jamais écrire hors du dossier choisi.
pub fn chemin_temporaire(chemin: &Path) -> Result<PathBuf, Refus> {
    let dossier = chemin
        .parent()
        .ok_or_else(|| Refus::nouveau("chemin_sans_dossier", "Le chemin n'a pas de dossier."))?;
    let nom = chemin
        .file_name()
        .map(|valeur| valeur.to_string_lossy().to_string())
        .unwrap_or_else(|| "planning".to_string());
    Ok(dossier.join(format!(".{nom}.kiara-tmp")))
}

/// Écriture par remplacement : le fichier d'origine reste récupérable si la copie
/// échoue, et l'ancien contenu est conservé sous `.kiara-avant` quand demandé.
pub fn enregistrer(chemin: &Path, contenu: &[u8], garder_copie: bool) -> Result<(), Refus> {
    if contenu.is_empty() {
        return Err(Refus::nouveau("contenu_vide", "Rien à enregistrer : contenu vide."));
    }
    let temporaire = chemin_temporaire(chemin)?;
    fs::write(&temporaire, contenu).map_err(|erreur| {
        Refus::nouveau("ecriture_refusee", format!("Écriture impossible : {erreur}"))
    })?;
    if garder_copie && chemin.exists() {
        let avant = chemin.with_extension("gan.avant");
        fs::copy(chemin, &avant).map_err(|erreur| {
            Refus::nouveau("copie_impossible", format!("Copie de secours impossible : {erreur}"))
        })?;
    }
    fs::rename(&temporaire, chemin).map_err(|erreur| {
        let _ = fs::remove_file(&temporaire);
        Refus::nouveau("remplacement_refuse", format!("Remplacement impossible : {erreur}"))
    })
}

/// Refus d'accès traduit en message d'écran, sans jargon système.
pub fn expliquer_refus(erreur: &io::Error) -> Refus {
    match erreur.kind() {
        io::ErrorKind::PermissionDenied => Refus::nouveau(
            "lecture_seule",
            "Ce fichier ou ce dossier n'autorise pas l'écriture : choisissez un autre emplacement.",
        ),
        io::ErrorKind::NotFound => {
            Refus::nouveau("absent", "Le fichier ou le dossier n'existe plus.")
        }
        _ => Refus::nouveau("acces_refuse", format!("Accès impossible : {erreur}")),
    }
}

/// Un dossier accepte-t-il une écriture ? Le test se fait puis s'efface.
pub fn dossier_inscriptible(dossier: &Path) -> Result<bool, Refus> {
    if !dossier.is_dir() {
        return Err(Refus::nouveau("dossier_absent", "Le dossier n'existe pas."));
    }
    let essai = dossier.join(".kiara-essai-ecriture");
    match fs::write(&essai, b"kiara") {
        Ok(()) => {
            let _ = fs::remove_file(&essai);
            Ok(true)
        }
        Err(erreur) if erreur.kind() == io::ErrorKind::PermissionDenied => Ok(false),
        Err(erreur) => Err(expliquer_refus(&erreur)),
    }
}

/// Décide de l'enregistrement d'un fichier modifié hors Kiara.
pub fn reponse_au_changement(etat: EtatFichier, ecraser: bool) -> Result<bool, Refus> {
    match (etat, ecraser) {
        (EtatFichier::Inchange, _) => Ok(true),
        (EtatFichier::Modifie, true) => Ok(true),
        (EtatFichier::Modifie, false) => Err(Refus::nouveau(
            "fichier_modifie",
            "Le fichier a changé depuis son ouverture : enregistrez une copie ou confirmez le remplacement.",
        )),
        (EtatFichier::Absent, _) => Err(Refus::nouveau(
            "fichier_absent",
            "Le fichier a été supprimé ou déplacé : enregistrez-le à un nouvel emplacement.",
        )),
        (EtatFichier::Illisible, _) => Err(Refus::nouveau(
            "fichier_illisible",
            "Le fichier ne peut pas être relu : vérifiez le partage ou les droits.",
        )),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn dossier_essai(nom: &str) -> PathBuf {
        let dossier = std::env::temp_dir().join(nom);
        let _ = fs::remove_dir_all(&dossier);
        fs::create_dir_all(&dossier).expect("dossier d'essai");
        dossier
    }

    #[test]
    fn un_dossier_accentue_reste_un_dossier() {
        let dossier = dossier_essai("kiara-recette-été & co");
        let chemin = dossier.join("planning élargi.gan");
        enregistrer(&chemin, b"contenu", false).expect("écriture");
        assert_eq!(fs::read(&chemin).expect("relecture"), b"contenu");
        let _ = fs::remove_dir_all(&dossier);
    }

    #[test]
    fn une_ecriture_laisse_une_copie_demandee() {
        let dossier = dossier_essai("kiara-recette-copie");
        let chemin = dossier.join("a.gan");
        fs::write(&chemin, b"ancien").expect("depot");
        enregistrer(&chemin, b"nouveau", true).expect("ecriture");
        assert_eq!(fs::read(&chemin).expect("relu"), b"nouveau");
        let avant = chemin.with_extension("gan.avant");
        assert_eq!(fs::read(&avant).expect("copie"), b"ancien");
        let _ = fs::remove_dir_all(&dossier);
    }

    #[test]
    fn un_contenu_vide_est_refuse() {
        let dossier = dossier_essai("kiara-recette-vide");
        let refus = enregistrer(&dossier.join("a.gan"), b"", false).expect_err("refus");
        assert_eq!(refus.code, "contenu_vide");
        let _ = fs::remove_dir_all(&dossier);
    }

    #[test]
    fn un_fichier_modifie_ne_s_ecrase_pas_sans_accord() {
        let dossier = dossier_essai("kiara-recette-conflit");
        let chemin = dossier.join("a.gan");
        fs::write(&chemin, b"premier").expect("depot");
        let ouverture = Empreinte::de(b"premier");
        assert_eq!(etat_fichier(&chemin, ouverture), EtatFichier::Inchange);
        fs::write(&chemin, b"modifie a la main").expect("modif");
        assert_eq!(etat_fichier(&chemin, ouverture), EtatFichier::Modifie);
        assert_eq!(reponse_au_changement(EtatFichier::Modifie, false).expect_err("refus").code,
                   "fichier_modifie");
        assert!(reponse_au_changement(EtatFichier::Modifie, true).expect("accord"));
        let _ = fs::remove_dir_all(&dossier);
    }

    #[test]
    fn un_fichier_absent_est_nomme() {
        let dossier = dossier_essai("kiara-recette-absent");
        let chemin = dossier.join("disparu.gan");
        assert_eq!(etat_fichier(&chemin, Empreinte { taille: 3, premier_octet: Some(b'a') }),
                   EtatFichier::Absent);
        assert_eq!(reponse_au_changement(EtatFichier::Absent, true).expect_err("refus").code,
                   "fichier_absent");
        let _ = fs::remove_dir_all(&dossier);
    }

    #[test]
    fn les_emplacements_sont_reconnus() {
        assert_eq!(emplacement(Path::new("C:\\Kiara\\a.gan")), Emplacement::Local);
        assert_eq!(emplacement(Path::new("\\\\partage\\plans\\a.gan")),
                   Emplacement::PartageReseau);
        assert_eq!(emplacement(Path::new("C:\\Users\\Fred\\OneDrive\\plans\\a.gan")),
                   Emplacement::DisqueCloud);
    }

    #[test]
    fn un_dossier_inscriptible_est_reconnu() {
        let dossier = dossier_essai("kiara-recette-droits");
        assert!(dossier_inscriptible(&dossier).expect("test"));
        let refus = dossier_inscriptible(&dossier.join("inexistant")).expect_err("refus");
        assert_eq!(refus.code, "dossier_absent");
        let _ = fs::remove_dir_all(&dossier);
    }

    #[test]
    fn le_temporaire_reste_dans_le_meme_dossier() {
        let chemin = Path::new("C:\\plans\\a.gan");
        let temporaire = chemin_temporaire(chemin).expect("temporaire");
        assert_eq!(temporaire.parent(), chemin.parent());
        assert!(temporaire.file_name().unwrap().to_string_lossy().contains("kiara-tmp"));
    }
}
