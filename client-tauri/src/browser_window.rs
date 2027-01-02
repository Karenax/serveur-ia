//! Détachement natif du navigateur intégré.
//!
//! Le navigateur du Bureau est rendu dans la fenêtre principale. Sur Windows,
//! cette commande ouvre le même Bureau dans une fenêtre secondaire dédiée,
//! sans accepter d’adresse fournie par la page : seule l’origine locale du
//! relais est reprise, sur la route fixe `/app?kiara-browser=detached`.
//!
//! Quatre règles :
//!
//! * la commande n’est acceptée que depuis la fenêtre `main`, et seulement
//!   lorsque son adresse est une origine `http://127.0.0.1:17841..17850` ;
//! * l’adresse de la fenêtre secondaire est reconstruite depuis cette origine
//!   validée, jamais depuis un paramètre de la page ni depuis une URL distante ;
//! * la fenêtre secondaire réutilise le `data_directory` de la fenêtre
//!   principale, donc les cookies `kiara_chat` et `kiara_agent` ;
//! * une seule fenêtre `browser` existe : un nouvel appel l’active au lieu
//!   d’en créer une seconde, et elle est détruite avec la fenêtre principale.
//!
//! Sous Windows, la construction d’une fenêtre WebView doit s’exécuter sur le
//! fil de l’interface. La commande est donc asynchrone : elle confie la
//! construction au fil principal par `run_on_main_thread`, puis attend la
//! confirmation sur un fil bloquant dédié. Aucun verrou du fil principal
//! n’est pris pendant cette attente.
use std::path::PathBuf;
use std::sync::mpsc;
use std::time::Duration;

use tauri::{AppHandle, Manager, Url, WebviewUrl, WebviewWindow, WebviewWindowBuilder, WindowEvent};

/// Libellé de l’unique fenêtre secondaire du navigateur.
pub const LABEL_NAVIGATEUR: &str = "browser";
/// Libellé de la fenêtre principale de Kiara.
const LABEL_PRINCIPAL: &str = "main";
/// Ports locaux du relais Kiara, identiques à la capacité `image-files`.
const PORTS_RELAIS: std::ops::RangeInclusive<u16> = 17841..=17850;
/// Route fixe rendue dans la fenêtre secondaire.
const ROUTE_DETACHEE: &str = "/app?kiara-browser=detached";

/// Réglages partagés avec la fenêtre principale, installés au démarrage.
#[derive(Clone, Default)]
pub struct EtatDetachement {
    /// Même dossier de données WebView que la fenêtre principale.
    pub data_directory: Option<PathBuf>,
    /// Mode de recette : la fenêtre secondaire reste cachée.
    pub hidden: bool,
}

/// Vrai pour une origine locale du relais Kiara, sans identifiants.
pub fn origine_relais_valide(url: &Url) -> bool {
    url.scheme() == "http"
        && url.host_str() == Some("127.0.0.1")
        && url.username().is_empty()
        && url.password().is_none()
        && url.port().is_some_and(|port| PORTS_RELAIS.contains(&port))
}

/// Construit la route fixe de la fenêtre détachée depuis une origine validée.
pub fn adresse_detachee(url: &Url) -> Option<Url> {
    if !origine_relais_valide(url) {
        return None;
    }
    let origine = format!("{}://{}:{}", url.scheme(), url.host_str()?, url.port()?);
    Url::parse(&format!("{origine}{ROUTE_DETACHEE}")).ok()
}

/// Vrai si la navigation reste sur l’origine locale autorisée.
pub fn meme_origine(next: &Url, origine: &(String, String, Option<u16>)) -> bool {
    next.scheme() == origine.0
        && next.host_str() == Some(origine.1.as_str())
        && next.port() == origine.2
}

fn ouvrir_ou_activer(app: &AppHandle, etat: &EtatDetachement, url: Url) -> Result<(), String> {
    if let Some(fenetre) = app.get_webview_window(LABEL_NAVIGATEUR) {
        // En mode recette caché, l’activation ne doit jamais révéler la fenêtre.
        if !etat.hidden {
            let _ = fenetre.show();
            let _ = fenetre.unminimize();
            let _ = fenetre.set_focus();
        }
        return Ok(());
    }
    let origine = (
        url.scheme().to_owned(),
        url.host_str().unwrap_or_default().to_owned(),
        url.port(),
    );
    let mut builder = WebviewWindowBuilder::new(app, LABEL_NAVIGATEUR, WebviewUrl::External(url))
        .title("Navigateur Kiara")
        .visible(!etat.hidden)
        .inner_size(1100.0, 720.0)
        .min_inner_size(480.0, 360.0)
        .on_navigation(move |next| meme_origine(&next, &origine));
    if let Some(directory) = &etat.data_directory {
        builder = builder.data_directory(directory.clone());
    }
    let fenetre = builder
        .build()
        .map_err(|_| "Impossible d’ouvrir la fenêtre du navigateur détaché.".to_string())?;
    let Some(principale) = app.get_webview_window(LABEL_PRINCIPAL) else {
        let _ = fenetre.destroy();
        return Err("La fenêtre principale de Kiara est introuvable.".to_string());
    };
    let navigateur = fenetre.clone();
    principale.on_window_event(move |event| {
        if matches!(event, WindowEvent::Destroyed) {
            if let Some(fenetre) = navigateur.app_handle().get_webview_window(LABEL_NAVIGATEUR) {
                let _ = fenetre.destroy();
            }
        }
    });
    if !etat.hidden {
        let _ = fenetre.set_focus();
    }
    Ok(())
}

/// Ouvre ou active l’unique fenêtre secondaire du navigateur.
///
/// Aucun argument n’est accepté : l’adresse est reconstruite depuis l’origine
/// locale validée de la fenêtre principale. La construction s’exécute sur le
/// fil de l’interface et la commande n’attend jamais en bloquant ce fil.
#[tauri::command]
pub async fn navigateur_detacher(
    app: AppHandle,
    fenetre: WebviewWindow,
) -> Result<(), String> {
    if fenetre.label() != LABEL_PRINCIPAL {
        return Err("Le détachement du navigateur n’est possible que depuis la fenêtre principale de Kiara.".to_string());
    }
    if !cfg!(windows) {
        return Err("Le détachement du navigateur est disponible uniquement sous Windows.".to_string());
    }
    let courante = fenetre
        .url()
        .map_err(|_| "Impossible de vérifier la page locale de Kiara.".to_string())?;
    let url = adresse_detachee(&courante)
        .ok_or_else(|| "Le détachement du navigateur n’est possible que depuis la page locale de Kiara.".to_string())?;
    let etat = app.state::<EtatDetachement>().inner().clone();
    let (fin, reception) = mpsc::sync_channel(1);
    let handle = app.clone();
    app.run_on_main_thread(move || {
        let _ = fin.send(ouvrir_ou_activer(&handle, &etat, url));
    })
    .map_err(|_| "Impossible de préparer la fenêtre du navigateur détaché.".to_string())?;
    tauri::async_runtime::spawn_blocking(move || reception.recv_timeout(Duration::from_secs(15)))
        .await
        .map_err(|_| "La fenêtre du navigateur détaché n’a pas répondu.".to_string())?
        .map_err(|_| "La fenêtre du navigateur détaché n’a pas répondu.".to_string())?
}

#[cfg(test)]
mod tests {
    use super::{adresse_detachee, meme_origine, origine_relais_valide, Url};

    #[test]
    fn accepte_uniquement_les_origines_du_relais_local() {
        for port in 17841..=17850 {
            assert!(origine_relais_valide(&Url::parse(&format!("http://127.0.0.1:{port}/chat")).unwrap()));
        }
        for value in [
            "http://127.0.0.1:17840/chat",
            "http://127.0.0.1:17851/chat",
            "https://127.0.0.1:17843/chat",
            "http://localhost:17843/chat",
            "http://user@127.0.0.1:17843/chat",
            "http://example.test:17843/chat",
        ] {
            assert!(!origine_relais_valide(&Url::parse(value).unwrap()), "{value}");
        }
        assert!(origine_relais_valide(&Url::parse("http://127.0.0.1:17843/chat#reglages").unwrap()));
    }

    #[test]
    fn la_fenetre_detachee_reprend_l_origine_sans_url_fournie() {
        let source = Url::parse("http://127.0.0.1:17843/app/projets?onglet=notes#top").unwrap();
        let cible = adresse_detachee(&source).unwrap();
        assert_eq!(cible.as_str(), "http://127.0.0.1:17843/app?kiara-browser=detached");
        assert_eq!(cible.query(), Some("kiara-browser=detached"));
        assert_eq!(cible.fragment(), None);
        assert!(adresse_detachee(&Url::parse("http://127.0.0.1:17851/chat").unwrap()).is_none());
        assert!(adresse_detachee(&Url::parse("http://example.test:17843/chat").unwrap()).is_none());
    }

    #[test]
    fn la_navigation_reste_sur_l_origine_autorisee() {
        let origine = ("http".to_string(), "127.0.0.1".to_string(), Some(17843));
        for value in [
            "http://127.0.0.1:17843/app?kiara-browser=detached",
            "http://127.0.0.1:17843/app/projets",
        ] {
            assert!(meme_origine(&Url::parse(value).unwrap(), &origine), "{value}");
        }
        for value in [
            "http://127.0.0.1:17844/app?kiara-browser=detached",
            "https://127.0.0.1:17843/app",
            "http://127.0.0.1.evil.test:17843/app",
            "http://example.test:17843/app",
        ] {
            assert!(!meme_origine(&Url::parse(value).unwrap(), &origine), "{value}");
        }
    }
}
