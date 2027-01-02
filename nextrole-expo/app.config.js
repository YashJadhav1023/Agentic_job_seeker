const fs = require('fs');
const path = require('path');

const base = require('./app.json');

module.exports = () => {
  const expo = { ...base.expo };
  const android = { ...(expo.android || {}) };

  const rawCode = (process.env.NEXTROLE_VERSION_CODE || '').trim();
  if (/^\d+$/.test(rawCode) && Number(rawCode) > 0) {
    android.versionCode = Number(rawCode);
  }

  const gsPath = path.join(__dirname, 'google-services.json');
  if (fs.existsSync(gsPath)) {
    android.googleServicesFile = './google-services.json';
  }

  const plugins = Array.isArray(expo.plugins) ? [...expo.plugins] : [];
  if (!plugins.includes('./plugins/withReleaseSigning')) {
    plugins.push('./plugins/withReleaseSigning');
  }

  return {
    ...base,
    expo: {
      ...expo,
      android,
      plugins,
    },
  };
};
