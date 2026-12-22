package com.yashjadhav.agentic_job_seeker;

import java.io.ByteArrayInputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.Signature;
import java.security.cert.CertificateFactory;

/** Shared by the Android bridge and the release job's offline integration test. */
final class UpdateTrust {
    static final String PIN = "dde1a681a67757e8afbf9655e00167901b0df3bad65807cc72c69068cd1b5c13";
    static final long MAX_SIZE = 200L * 1024 * 1024;
    private UpdateTrust() {}

    static void require(boolean valid) {
        if (!valid) throw new SecurityException("Update verification failed");
    }

    static String cacheName(String sha256) {
        require(sha256.matches("[0-9a-f]{64}"));
        return sha256 + ".apk";
    }

    static void checkTime(long start, int seconds) throws java.io.InterruptedIOException {
        if (Thread.currentThread().isInterrupted() || System.nanoTime() - start >= seconds * 1_000_000_000L) {
            throw new java.io.InterruptedIOException("Update transfer stopped");
        }
    }

    static boolean allowed(String value) {
        URI uri = URI.create(value);
        return "https".equals(uri.getScheme()) && uri.getUserInfo() == null && uri.getPort() == -1
            && ("github.com".equals(uri.getHost()) || "release-assets.githubusercontent.com".equals(uri.getHost())
            || "objects.githubusercontent.com".equals(uri.getHost()));
    }

    private static String hex(byte[] bytes) {
        StringBuilder out = new StringBuilder();
        for (byte b : bytes) {
            out.append(Character.forDigit((b >> 4) & 15, 16));
            out.append(Character.forDigit(b & 15, 16));
        }
        return out.toString();
    }

    static String digest(byte[] bytes) throws Exception {
        return hex(MessageDigest.getInstance("SHA-256").digest(bytes));
    }

    static void verify(byte[] certificate, String pin, byte[] payload, byte[] signature) throws Exception {
        require(digest(certificate).equals(pin));
        Signature rsa = Signature.getInstance("SHA256withRSA");
        rsa.initVerify(CertificateFactory.getInstance("X.509")
                .generateCertificate(new ByteArrayInputStream(certificate)));
        rsa.update("NextRole update v1\n".getBytes(StandardCharsets.UTF_8));
        rsa.update(payload);
        require(rsa.verify(signature));
    }

    static void archive(String installedId, long installed, String downloadedId, long downloaded,
                        long expected, String trusted, String signer) {
        require(installedId.equals(downloadedId) && downloaded > installed
                && downloaded == expected && trusted.equals(signer));
    }

    static void copy(InputStream in, File destination, long size, String sum) throws Exception {
        boolean complete = false;
        try {
            try (FileOutputStream out = new FileOutputStream(destination)) {
                checkStream(in, out, size, sum);
                out.getFD().sync();
            }
            complete = true;
        } finally {
            if (!complete && destination.exists() && !destination.delete()) {
                throw new IOException("Cannot remove incomplete update");
            }
        }
    }

    static void checkStream(InputStream in, FileOutputStream out, long size, String sum) throws Exception {
        require(size > 0 && size <= MAX_SIZE);
        MessageDigest sha = MessageDigest.getInstance("SHA-256");
        byte[] block = new byte[64 * 1024];
        long count = 0;
        int n;
        long start = System.nanoTime();
        while ((n = in.read(block)) != -1) {
            checkTime(start, 300);
            count += n;
            require(count <= size);
            sha.update(block, 0, n);
            if (out != null) out.write(block, 0, n);
        }
        require(count == size && hex(sha.digest()).equals(sum));
    }
}
