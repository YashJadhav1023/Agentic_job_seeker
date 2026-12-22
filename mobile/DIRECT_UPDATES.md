# Directly installing and upgrading NextRole

Use the [official rolling release](https://github.com/YashJadhav1023/Agentic_job_seeker/releases/tag/latest).
Build 20 predates the updater. Install the first upgraded APK manually over the existing copy.
Keep the existing app installed to retain its data. Android must recognize the same package and signing key.

## Trust and publication

Only the main branch release job publishes the existing `latest` pre-release.
The APK and `nextrole-update.json` come from the same build. Update `mobile/release-notes.txt`
with each user-visible change. Keep the release workflow's run counter increasing.
Re-running an old job reuses its version code and cannot upgrade a newer installation.
Check the release APK with Android SDK Build Tools before distributing it.

```sh
apksigner verify --verbose --print-certs agentic-job-seeker.apk
aapt dump badging agentic-job-seeker.apk
```

Expected package is `com.yashjadhav.agentic_job_seeker`.
The original Build 20 signer certificate SHA-256 is
`dde1a681a67757e8afbf9655e00167901b0df3bad65807cc72c69068cd1b5c13`.
This is the public certificate fingerprint, which stays the same across builds.
The APK file digest changes with each build.

The release job verifies the signed APK, then signs the UTF-8 manifest with the same
key using SHA256withRSA and the prefix `NextRole update v1\n` (one LF).
The envelope stores standard Base64 `payload` and `signature`. Only the decoded bytes
are signed, with the prefix. The payload identifies the package, version code and
name, expected signer, changelog, size, APK digest and fixed GitHub download URL.

On Home the app checks once per session. To retry, use Settings → Check for updates.
An incomplete rolling replacement, mismatched signer, altered payload, wrong hash or
downgrade must never open the installer. Retry after publication finishes. The app
sends no Job Hub credentials to GitHub. Android asks for confirmation. If prompted on
Android 8+, open Android settings, select Job Seeker, enable **Allow from this source**,
return and tap **Install update**. You may turn the permission off afterward.
Managed devices may require administrator approval.

## Offline key escrow and recovery

1. Locate the original release keystore on the owner's trusted offline machine.
   GitHub Actions secrets cannot substitute for a recoverable original. If the
   original is missing, keep the current signing setup intact and locate an
   existing encrypted backup. Do not generate a replacement key for an upgrade.
2. On an offline machine with an encrypted working disk, confirm the certificate
   digest with `keytool -list -v -keystore release.jks`. Enter credentials at
   the prompt. Compare against the fingerprint above.
3. Encrypt a copy with an offline recovery recipient, for example
   `age -R recovery-recipients.txt -o nextrole-release.jks.age release.jks`.
   Verify the recipient with the owner first. Keep two encrypted copies on
   separate offline media in different physical locations. Keep the recovery
   private identity separately. Escrow the alias and passwords in an independent
   encrypted password manager. Record how the owner can recover both.
4. Quarterly, restore from each medium in a fresh encrypted temporary volume
   using `age -d -i recovery-identity.txt -o restored.jks nextrole-release.jks.age`.
   Repeat the fingerprint check. Sign a disposable unsigned test APK offline with
   `apksigner sign --ks restored.jks --out drill.apk unsigned.apk` and verify it.
   Record the date, result and public fingerprint only. Destroy the temporary
   volume after the drill. Never upload the drill APK.
5. During actual recovery, restore the validated original and replace the
   existing repository secrets through GitHub's protected interface.
   Use the same alias and passwords and the Base64 of the binary keystore.
   Never print those values, pass them as command-line arguments, or commit them.
   Check the next signed artifact on an isolated emulator with the previous
   release installed before distributing it.

Reference material includes [Android app signing](https://developer.android.com/studio/publish/app-signing)
and [granting temporary file access](https://developer.android.com/reference/androidx/core/content/FileProvider).
