use tauri::{Url, WebviewWindow};
use webkit2gtk::{
    gio, glib::prelude::Cast, NavigationPolicyDecision, NavigationPolicyDecisionExt,
    NavigationType, PolicyDecisionExt, PolicyDecisionType, URIRequestExt, WebViewExt,
};

#[derive(Debug, PartialEq, Eq)]
enum Popup {
    Delegate,
    Block,
    OpenExternally,
}

fn popup_policy(target: &Url, relay_origin: &str, from_relay: bool, trusted_click: bool) -> Popup {
    if target.origin().ascii_serialization() == relay_origin {
        return Popup::Delegate;
    }
    if from_relay
        && trusted_click
        && target.scheme() == "https"
        && target.has_host()
        && target.username().is_empty()
        && target.password().is_none()
    {
        return Popup::OpenExternally;
    }
    Popup::Block
}

pub(super) fn install(window: &WebviewWindow, relay_origin: String) -> tauri::Result<()> {
    window.with_webview(move |platform| {
        platform.inner().connect_decide_policy(move |source, decision, kind| {
            if kind != PolicyDecisionType::NewWindowAction {
                return false;
            }
            let Some(action) = decision
                .downcast_ref::<NavigationPolicyDecision>()
                .and_then(NavigationPolicyDecisionExt::navigation_action)
            else {
                decision.ignore();
                return true;
            };
            let Some(target) = action
                .request()
                .and_then(|request| request.uri())
                .and_then(|uri| Url::parse(uri.as_str()).ok())
            else {
                decision.ignore();
                return true;
            };
            let from_relay = source
                .uri()
                .and_then(|uri| Url::parse(uri.as_str()).ok())
                .is_some_and(|url| url.origin().ascii_serialization() == relay_origin);
            let trusted_click = action.navigation_type() == NavigationType::LinkClicked
                && action.is_user_gesture();
            let policy = popup_policy(&target, &relay_origin, from_relay, trusted_click);
            if policy == Popup::Delegate {
                return false;
            }
            decision.ignore();
            if policy == Popup::OpenExternally
                && gio::AppInfo::launch_default_for_uri(
                    target.as_str(),
                    None::<&gio::AppLaunchContext>,
                )
                .is_err()
            {
                eprintln!("Impossible d’ouvrir le lien HTTPS.");
            }
            true
        });
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    const RELAY: &str = "http://127.0.0.1:28431";

    fn classify(url: &str, from_relay: bool, trusted_click: bool) -> Popup {
        popup_policy(&Url::parse(url).unwrap(), RELAY, from_relay, trusted_click)
    }

    #[test]
    fn opens_only_a_credential_free_https_click_from_the_relay() {
        let link = "https://example.test/a?b=c#d";
        assert_eq!(classify(link, true, true), Popup::OpenExternally);
        assert_eq!(classify(link, true, false), Popup::Block);
        assert_eq!(classify(link, false, true), Popup::Block);
        for invalid in [
            "http://example.test/a",
            "http://127.0.0.1:28432/a",
            "https://alice@example.test/a",
            "https://:secret@example.test/a",
            "file:///tmp/report",
            "mailto:contact@example.test",
            "javascript:void(0)",
            "blob:https://example.test/fixture",
            "data:text/plain,fixture",
        ] {
            assert_eq!(classify(invalid, true, true), Popup::Block, "{invalid}");
        }
    }

    #[test]
    fn delegates_the_local_relay_and_renderer_downloads() {
        for internal in [
            "http://127.0.0.1:28431/v1/download",
            "blob:http://127.0.0.1:28431/fixture",
        ] {
            assert_eq!(classify(internal, true, true), Popup::Delegate, "{internal}");
        }
    }
}
