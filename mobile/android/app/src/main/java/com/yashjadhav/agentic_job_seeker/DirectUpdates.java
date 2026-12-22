package com.yashjadhav.agentic_job_seeker;

import android.app.Activity;
import android.content.Intent;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Build;
import android.provider.Settings;
import android.util.Base64;

import androidx.core.content.FileProvider;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.HashMap;
import java.util.Map;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

import io.flutter.plugin.common.BinaryMessenger;
import io.flutter.plugin.common.MethodChannel;

/** Fetch public release assets without the user's Job Hub credentials. */
public final class DirectUpdates {
    private static final String BASE = "https://github.com/YashJadhav1023/Agentic_job_seeker/releases/download/latest/";
    private static final String APK = BASE + "agentic-job-seeker.apk";
    private static final String META = BASE + "nextrole-update.json";
    private final Activity activity;
    private final MethodChannel channel;
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    // Access only on the worker. No URL or filesystem path comes from Flutter.
    private JSONObject offer;

    public DirectUpdates(Activity activity, BinaryMessenger messenger) {
        this.activity = activity;
        channel = new MethodChannel(messenger, "nextrole/updates");
        channel.setMethodCallHandler((call, result) -> {
            if ("permission".equals(call.method)) {
                showPermission(result);
                return;
            }
            worker.execute(() -> {
                try {
                    switch (call.method) {
                        case "check":
                            Map<String, Object> data = check();
                            complete(() -> result.success(data));
                            break;
                        case "download":
                            download();
                            complete(() -> result.success(null));
                            break;
                        case "install":
                            File file = verifiedFile();
                            complete(() -> install(file, result));
                            break;
                        default:
                            complete(result::notImplemented);
                    }
                } catch (IOException e) {
                    complete(() -> result.error("network", null, null));
                } catch (Exception e) {
                    complete(() -> result.error("untrusted", null, null));
                }
            });
        });
    }

    public void close() {
        channel.setMethodCallHandler(null);
        worker.shutdownNow();
    }

    private void complete(Runnable action) {
        activity.runOnUiThread(() -> {
            if (!worker.isShutdown() && !activity.isDestroyed() && !activity.isFinishing()) action.run();
        });
    }

    private static HttpURLConnection open(String asset) throws Exception {
        URL url = new URL(asset);
        for (int i = 0; i < 5; i++) {
            UpdateTrust.require(UpdateTrust.allowed(url.toString()));
            HttpURLConnection connection = (HttpURLConnection) url.openConnection();
            connection.setUseCaches(false);
            connection.setInstanceFollowRedirects(false);
            connection.setConnectTimeout(10000);
            connection.setReadTimeout(25000);
            connection.setRequestProperty("Accept-Encoding", "identity");
            try {
                int status = connection.getResponseCode();
                if (status == 200) return connection;
                String next = connection.getHeaderField("Location");
                if (status < 300 || status >= 400 || next == null) throw new IOException("Release unavailable");
                url = new URL(url, next);
            } catch (Exception e) {
                connection.disconnect();
                throw e;
            }
            connection.disconnect();
        }
        throw new IOException("Too many redirects");
    }

    @SuppressWarnings("deprecation")
    private static int flags() {
        return Build.VERSION.SDK_INT >= 28 ? PackageManager.GET_SIGNING_CERTIFICATES : PackageManager.GET_SIGNATURES;
    }

    @SuppressWarnings("deprecation")
    private static byte[] signer(PackageInfo info) {
        android.content.pm.Signature[] certs = Build.VERSION.SDK_INT >= 28
                ? info.signingInfo.getApkContentsSigners() : info.signatures;
        UpdateTrust.require(certs != null && certs.length == 1);
        return certs[0].toByteArray();
    }

    @SuppressWarnings("deprecation")
    private static long version(PackageInfo info) {
        return Build.VERSION.SDK_INT >= 28 ? info.getLongVersionCode() : info.versionCode;
    }

    private PackageInfo installed() throws Exception {
        return activity.getPackageManager().getPackageInfo(activity.getPackageName(), flags());
    }

    private Map<String, Object> check() throws Exception {
        offer = null;
        PackageInfo current = installed();
        byte[] cert = signer(current);
        UpdateTrust.require(UpdateTrust.PIN.equals(UpdateTrust.digest(cert)));
        HttpURLConnection response = open(META);
        ByteArrayOutputStream raw = new ByteArrayOutputStream();
        try (InputStream in = response.getInputStream()) {
            byte[] buffer = new byte[4096];
            int n;
            long start = System.nanoTime();
            while ((n = in.read(buffer)) != -1) {
                UpdateTrust.checkTime(start, 30);
                UpdateTrust.require(raw.size() + n <= 16384);
                raw.write(buffer, 0, n);
            }
        } finally {
            response.disconnect();
        }
        JSONObject envelope = new JSONObject(raw.toString("UTF-8"));
        byte[] payload = Base64.decode(envelope.getString("payload"), Base64.DEFAULT);
        byte[] signature = Base64.decode(envelope.getString("signature"), Base64.DEFAULT);
        UpdateTrust.verify(cert, UpdateTrust.PIN, payload, signature);
        JSONObject release = new JSONObject(new String(payload, StandardCharsets.UTF_8));
        long code = release.getLong("versionCode");
        long size = release.getLong("size");
        UpdateTrust.require(code > 0 && size > 0 && size <= UpdateTrust.MAX_SIZE
                && APK.equals(release.getString("downloadUrl"))
                && current.packageName.equals(release.getString("packageName"))
                && UpdateTrust.PIN.equals(release.getString("signerSha256"))
                && release.getString("sha256").matches("[0-9a-f]{64}"));
        Map<String, Object> result = new HashMap<>();
        result.put("installed", version(current));
        result.put("code", code);
        result.put("bytes", size);
        result.put("name", release.getString("versionName"));
        result.put("notes", release.getString("changelog"));
        if (code > version(current)) offer = release;
        return result;
    }

    private File cache() throws Exception {
        UpdateTrust.require(offer != null);
        File dir = new File(activity.getCacheDir(), "nextrole-updates");
        if (!dir.isDirectory() && !dir.mkdirs()) throw new IOException("Cache unavailable");
        return new File(dir, UpdateTrust.cacheName(offer.getString("sha256")));
    }

    private void download() throws Exception {
        File file = cache();
        long bytes = offer.getLong("size");
        String sum = offer.getString("sha256");
        if (file.isFile()) {
            try {
                verifiedFile();
                return;
            } catch (Exception stale) {
                if (!file.delete()) throw new IOException("Cannot replace stale update");
            }
        }
        // Android may still have a previous version open. Publish a complete, immutable file.
        File partial = File.createTempFile("download-", ".part", activity.getCacheDir());
        try {
            HttpURLConnection response = open(APK);
            try (InputStream input = response.getInputStream()) {
                UpdateTrust.copy(input, partial, bytes, sum);
            } finally {
                response.disconnect();
            }
            if (!partial.renameTo(file)) throw new IOException("Cannot finish update");
        } finally {
            if (partial.exists() && !partial.delete()) throw new IOException("Cannot clear partial file");
        }
        verifiedFile();
    }

    private File verifiedFile() throws Exception {
        File file = cache();
        try (InputStream input = new FileInputStream(file)) {
            UpdateTrust.checkStream(input, null, offer.getLong("size"), offer.getString("sha256"));
        }
        PackageInfo current = installed();
        PackageInfo candidate = activity.getPackageManager().getPackageArchiveInfo(file.getPath(), flags());
        UpdateTrust.require(candidate != null && offer.getString("versionName").equals(candidate.versionName));
        String pin = UpdateTrust.digest(signer(current));
        UpdateTrust.require(UpdateTrust.PIN.equals(pin));
        UpdateTrust.archive(current.packageName, version(current), candidate.packageName, version(candidate),
                offer.getLong("versionCode"), pin, UpdateTrust.digest(signer(candidate)));
        return file;
    }

    private void showPermission(MethodChannel.Result result) {
        try {
            if (Build.VERSION.SDK_INT >= 26) {
                Intent settings = new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                        Uri.parse("package:" + activity.getPackageName()));
                activity.startActivity(settings);
            }
            result.success(null);
        } catch (RuntimeException e) {
            result.error("settings", null, null);
        }
    }

    @SuppressWarnings("deprecation")
    private void install(File file, MethodChannel.Result result) {
        try {
            if (Build.VERSION.SDK_INT >= 26 && !activity.getPackageManager().canRequestPackageInstalls()) {
                result.success("permission");
                return;
            }
            Uri uri = FileProvider.getUriForFile(activity, activity.getPackageName() + ".updates", file);
            Intent intent = new Intent(Intent.ACTION_INSTALL_PACKAGE, uri)
                    .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
            activity.startActivity(intent);
            result.success("opened");
        } catch (RuntimeException e) {
            result.error("installer", null, null);
        }
    }
}
