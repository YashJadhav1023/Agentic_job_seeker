const { withAndroidManifest } = require('expo/config-plugins');

/**
 * Disables Android 14+ predictive back callback (enableOnBackInvokedCallback=false)
 * so hardware/gesture Back works reliably with RN 0.76.9 / react-native-screens ~4.4.0
 * on targetSdk 36 instead of exiting straight to the launcher.
 * Also enforces HTTPS-only traffic (usesCleartextTraffic=false) + no backup.
 */
module.exports = function withBackInvoked(config) {
  return withAndroidManifest(config, (modConfig) => {
    const app = modConfig.modResults.manifest.application?.[0];
    if (app && app.$) {
      app.$['android:enableOnBackInvokedCallback'] = 'false';
      app.$['android:usesCleartextTraffic'] = 'false';
      app.$['android:allowBackup'] = 'false';
    }
    return modConfig;
  });
};
