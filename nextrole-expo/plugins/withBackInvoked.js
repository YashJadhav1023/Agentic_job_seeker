const { withAndroidManifest } = require('expo/config-plugins');

/**
 * Enables Android 14+ predictive back gesture (enableOnBackInvokedCallback)
 * and enforces HTTPS-only traffic (usesCleartextTraffic=false) + no backup.
 */
module.exports = function withBackInvoked(config) {
  return withAndroidManifest(config, (modConfig) => {
    const app = modConfig.modResults.manifest.application?.[0];
    if (app && app.$) {
      app.$['android:enableOnBackInvokedCallback'] = 'true';
      app.$['android:usesCleartextTraffic'] = 'false';
      app.$['android:allowBackup'] = 'false';
    }
    return modConfig;
  });
};
