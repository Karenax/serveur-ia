use base64::{engine::general_purpose::STANDARD, Engine};
use ring::signature::{UnparsedPublicKey, ED25519};
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::{
    fs::{File, OpenOptions},
    io::Read,
    os::windows::fs::OpenOptionsExt,
    path::{Path, PathBuf},
    ptr::{null, null_mut},
};
use windows_sys::Win32::{
    Foundation::LocalFree,
    Security::Cryptography::{CryptUnprotectData, CRYPTPROTECT_UI_FORBIDDEN, CRYPT_INTEGER_BLOB},
};

const PROFILE_LIMIT: u64 = 131_072;
const INSTALLER_LIMIT: u64 = 256 * 1024 * 1024;
const DESKTOP_PROTOCOL: u32 = 4;

#[derive(Deserialize)]
pub struct UpdateOffer {
    installer: PathBuf,
    release: SignedRelease,
}

#[derive(Deserialize)]
struct SignedRelease {
    #[serde(flatten)]
    manifest: ReleaseManifest,
    signature: String,
}

// Field order is the canonical order shared with kiara_shared.releases.verify.
#[derive(Deserialize, Serialize)]
struct ReleaseManifest {
    bytes: u64,
    protocol: u32,
    sha256: String,
    version: String,
}

fn release_version(value: &str) -> Option<(u16, u16, u16)> {
    let mut parts = value.split('.');
    let mut number = || {
        let part = parts.next()?;
        if part.is_empty()
            || part.len() > 4
            || (part.len() > 1 && part.starts_with('0'))
            || !part.bytes().all(|byte| byte.is_ascii_digit())
        {
            return None;
        }
        part.parse::<u16>().ok()
    };
    let version = (number()?, number()?, number()?);
    parts.next().is_none().then_some(version)
}

fn app_data() -> Option<PathBuf> {
    let path = PathBuf::from(std::env::var_os("LOCALAPPDATA")?);
    path.is_absolute().then(|| path.join("QwenClient"))
}

#[derive(Deserialize)]
struct Profile {
    url: String,
    token: String,
    update_public_key: String,
}

fn profile_details(protected: &mut [u8]) -> Option<Profile> {
    let source = CRYPT_INTEGER_BLOB {
        cbData: protected.len().try_into().ok()?,
        pbData: protected.as_mut_ptr(),
    };
    let mut destination = CRYPT_INTEGER_BLOB {
        cbData: 0,
        pbData: null_mut(),
    };
    // Both blobs live until the call returns. Windows allocates the result.
    unsafe {
        if CryptUnprotectData(
            &source,
            null_mut(),
            null(),
            null(),
            null(),
            CRYPTPROTECT_UI_FORBIDDEN,
            &mut destination,
        ) == 0
        {
            return None;
        }
        if destination.pbData.is_null() {
            return None;
        }
        let bytes = std::slice::from_raw_parts(destination.pbData, destination.cbData as usize);
        let parsed = serde_json::from_slice(bytes).ok();
        LocalFree(destination.pbData.cast());
        parsed
    }
}

/// Read the trust anchor from the saved profile, independently of the relay update event.
pub fn trusted_key(identity: &str) -> Option<[u8; 32]> {
    let mut protected = Vec::new();
    File::open(app_data()?.join("tauri-profile.dpapi"))
        .ok()?
        .take(PROFILE_LIMIT + 1)
        .read_to_end(&mut protected)
        .ok()?;
    if protected.is_empty() || protected.len() as u64 > PROFILE_LIMIT {
        return None;
    }
    let profile = profile_details(&mut protected)?;
    let mut id = Sha256::new();
    id.update(profile.url.as_bytes());
    id.update(profile.token.as_bytes());
    let expected = format!("{:x}", id.finalize());
    if &expected[..20] != identity {
        return None;
    }
    STANDARD
        .decode(profile.update_public_key)
        .ok()?
        .try_into()
        .ok()
}

impl UpdateOffer {
    pub fn parse(line: &str) -> Option<Self> {
        let data = line
            .strip_suffix('\n')?
            .trim_end_matches('\r')
            .strip_prefix("KIARA_RELAY_UPDATE ")?;
        serde_json::from_str(data).ok()
    }

    fn authenticate(&self, key: &[u8; 32], current: &str) -> Option<&ReleaseManifest> {
        let manifest = &self.release.manifest;
        let version = release_version(&manifest.version)?;
        if manifest.protocol != DESKTOP_PROTOCOL
            || version.0 != 4
            || version <= release_version(current)?
            || !(1..=INSTALLER_LIMIT).contains(&manifest.bytes)
            || manifest.sha256.len() != 64
            || !manifest
                .sha256
                .bytes()
                .all(|byte| byte.is_ascii_hexdigit() && !byte.is_ascii_uppercase())
            || !self.installer.is_absolute()
            || self.installer.file_name()?.to_str()?
                != format!("Kiara_{}_x64-setup.exe", manifest.version)
        {
            return None;
        }
        let signature = STANDARD.decode(&self.release.signature).ok()?;
        let canonical = serde_json::to_vec(manifest).ok()?;
        UnparsedPublicKey::new(&ED25519, key)
            .verify(&canonical, &signature)
            .ok()?;
        Some(manifest)
    }

    pub fn verify(&self, key: &[u8; 32], current: &str) -> Option<(PathBuf, File)> {
        let manifest = self.authenticate(key, current)?;
        verified_installer(
            &app_data()?.join("desktop-updates"),
            &self.installer,
            manifest,
        )
    }
}

fn verified_installer(
    root: &Path,
    installer: &Path,
    expected: &ReleaseManifest,
) -> Option<(PathBuf, File)> {
    let stage = installer.parent()?;
    let stage_name = stage.file_name()?.to_str()?;
    if stage.parent()? != root || !stage_name.starts_with("kiara-update-") {
        return None;
    }
    let canonical_root = root.parent()?.canonicalize().ok()?.join(root.file_name()?);
    let canonical_stage = canonical_root.join(stage_name);
    let canonical_installer = canonical_stage.join(installer.file_name()?);
    if stage.canonicalize().ok()? != canonical_stage
        || installer.canonicalize().ok()? != canonical_installer
    {
        return None;
    }
    // Keep the verified file open without write or delete sharing until CreateProcess succeeds.
    let mut file = OpenOptions::new()
        .read(true)
        .share_mode(1)
        .open(&canonical_installer)
        .ok()?;
    let metadata = file.metadata().ok()?;
    if !metadata.is_file() || metadata.len() != expected.bytes {
        return None;
    }
    let mut digest = Sha256::new();
    if std::io::copy(&mut file, &mut digest).ok()? != expected.bytes
        || format!("{:x}", digest.finalize()) != expected.sha256
    {
        return None;
    }
    Some((canonical_installer, file))
}

#[cfg(test)]
mod tests {
    use super::*;
    use ring::signature::{Ed25519KeyPair, KeyPair};

    #[test]
    fn update_offer_requires_a_signed_manifest_with_a_newer_compatible_version() {
        let signer = Ed25519KeyPair::from_seed_unchecked(&[7; 32]).unwrap();
        let key = signer.public_key().as_ref().try_into().unwrap();
        let sha = "a".repeat(64);
        let canonical =
            format!(r#"{{"bytes":42,"protocol":4,"sha256":"{sha}","version":"4.0.34"}}"#);
        let signature = STANDARD.encode(signer.sign(canonical.as_bytes()));
        let installer = r"C:\Données de recette\Kiara_4.0.34_x64-setup.exe";
        let mut release: serde_json::Value = serde_json::from_str(&canonical).unwrap();
        release["signature"] = signature.into();
        let line = |release| {
            format!(
                "KIARA_RELAY_UPDATE {}\r\n",
                serde_json::json!({"installer": installer, "release": release})
            )
        };
        let candidate = UpdateOffer::parse(&line(release.clone())).unwrap();
        assert!(candidate.authenticate(key, "4.0.33").is_some());
        assert!(candidate.authenticate(&[0; 32], "4.0.33").is_none());
        assert!(candidate.authenticate(key, "4.0.34").is_none());
        release["bytes"] = 43.into();
        assert!(UpdateOffer::parse(&line(release))
            .unwrap()
            .authenticate(key, "4.0.33")
            .is_none());
    }

    #[test]
    fn staged_installer_requires_the_expected_directory_size_and_digest() {
        use std::{
            fs,
            time::{SystemTime, UNIX_EPOCH},
        };
        let identity = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let root = std::env::temp_dir().join(format!("kiara-update-test-{identity}"));
        let stage = root.join("kiara-update-fixture");
        fs::create_dir_all(&stage).unwrap();
        let installer = stage.join("Kiara_4.0.34_x64-setup.exe");
        let bytes = b"isolated installer fixture";
        fs::write(&installer, bytes).unwrap();
        let mut expected = ReleaseManifest {
            bytes: bytes.len() as u64,
            protocol: DESKTOP_PROTOCOL,
            sha256: format!("{:x}", Sha256::digest(bytes)),
            version: "4.0.34".into(),
        };
        assert!(verified_installer(&root, &installer, &expected).is_some());
        assert!(verified_installer(&root.join("other"), &installer, &expected).is_none());
        expected.bytes += 1;
        assert!(verified_installer(&root, &installer, &expected).is_none());
        expected.bytes -= 1;
        expected.sha256 = "0".repeat(64);
        assert!(verified_installer(&root, &installer, &expected).is_none());
        fs::remove_file(installer).unwrap();
        fs::remove_dir(stage).unwrap();
        fs::remove_dir(root).unwrap();
    }
}
