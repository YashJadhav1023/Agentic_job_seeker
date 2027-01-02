const { withAppBuildGradle } = require('expo/config-plugins');

/**
 * Configures signingConfigs.release from environment variables only when KEYSTORE_PATH is set.
 * Replaces buildTypes.release FIRST so the regex cannot accidentally match signingConfigs.release.
 * Never embeds credentials in generated Gradle files or source control.
 */
module.exports = function withReleaseSigning(config) {
  return withAppBuildGradle(config, (mod) => {
    let contents = mod.modResults.contents;
    if (contents.includes('NEXTROLE_RELEASE_SIGNING')) {
      return mod;
    }

    const releaseBlock = `
        // NEXTROLE_RELEASE_SIGNING
        release {
            def ksPath = System.getenv("KEYSTORE_PATH")
            if (ksPath != null && !ksPath.trim().isEmpty()) {
                storeFile file(ksPath)
                storePassword System.getenv("KEYSTORE_PASSWORD")
                keyAlias System.getenv("KEY_ALIAS")
                keyPassword System.getenv("KEY_PASSWORD")
            }
        }`;

    // Step 1: update buildTypes.release BEFORE inserting signingConfigs.release.
    const next = contents.replace(
      /(buildTypes\s*\{[\s\S]*?release\s*\{[\s\S]*?signingConfig\s+)signingConfigs\.debug/,
      `$1(System.getenv("KEYSTORE_PATH") ? signingConfigs.release : signingConfigs.debug)`
    );
    if (next === contents) {
      throw new Error('withReleaseSigning: could not find buildTypes.release signingConfig');
    }
    contents = next;

    // Step 2: insert signingConfigs.release inside signingConfigs.
    const withCfg = contents.replace(
      /(signingConfigs\s*\{[\s\S]*?debug\s*\{[\s\S]*?\})/,
      `$1${releaseBlock}`
    );
    if (withCfg === contents) {
      throw new Error('withReleaseSigning: could not find signingConfigs.debug block');
    }

    mod.modResults.contents = withCfg;
    return mod;
  });
};
