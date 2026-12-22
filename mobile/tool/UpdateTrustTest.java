package com.yashjadhav.agentic_job_seeker;

import java.io.ByteArrayInputStream;
import java.io.File;
import java.nio.file.Files;

public final class UpdateTrustTest {
    static void require(boolean ok) { if (!ok) throw new AssertionError(); }
    interface Attempt { void run() throws Exception; }
    static void rejected(Attempt attempt) throws Exception {
        try { attempt.run(); } catch (SecurityException expected) { return; }
        throw new AssertionError("Untrusted update accepted");
    }
    public static void main(String[] args) throws Exception {
        File dir = new File(args[0]);
        byte[] cert = Files.readAllBytes(new File(dir, "cert").toPath());
        byte[] data = Files.readAllBytes(new File(dir, "payload").toPath());
        byte[] sig = Files.readAllBytes(new File(dir, "sig").toPath());
        String pin = UpdateTrust.digest(cert);
        UpdateTrust.verify(cert, pin, data, sig);
        rejected(() -> UpdateTrust.verify(cert, UpdateTrust.PIN, data, sig));
        data[0] ^= 1;
        rejected(() -> UpdateTrust.verify(cert, pin, data, sig));
        data[0] ^= 1;
        sig[sig.length - 1] ^= 1;
        rejected(() -> UpdateTrust.verify(cert, pin, data, sig));
        String name = "com.yashjadhav.agentic_job_seeker";
        UpdateTrust.archive(name, 20, name, 21, 21, pin, pin);
        rejected(() -> UpdateTrust.archive(name, 20, "other", 21, 21, pin, pin));
        rejected(() -> UpdateTrust.archive(name, 20, name, 20, 20, pin, pin));
        rejected(() -> UpdateTrust.archive(name, 20, name, 19, 19, pin, pin));
        rejected(() -> UpdateTrust.archive(name, 20, name, 21, 22, pin, pin));
        rejected(() -> UpdateTrust.archive(name, 20, name, 21, 21, pin, "other"));
        byte[] blob = {1,2,3};
        String hash = UpdateTrust.digest(blob);
        File file = new File(dir, "download");
        UpdateTrust.copy(new ByteArrayInputStream(blob), file, 3, hash);
        require(file.length() == 3);
        require(!UpdateTrust.cacheName(hash).equals(UpdateTrust.cacheName(pin)));
        rejected(() -> UpdateTrust.cacheName("../somewhere"));
        Thread.currentThread().interrupt();
        try {
            UpdateTrust.copy(new ByteArrayInputStream(blob), file, 3, hash);
            throw new AssertionError("Did not cancel interrupted update");
        } catch (java.io.InterruptedIOException expected) {
            require(!file.exists());
        } finally {
            Thread.interrupted();
        }
        try {
            UpdateTrust.checkTime(System.nanoTime() - 400_000_000_000L, 300);
            throw new AssertionError("Per-read timeouts cannot enforce the overall deadline");
        } catch (java.io.InterruptedIOException expected) { /* expected */ }
        rejected(() -> UpdateTrust.copy(new ByteArrayInputStream(blob), file, 2, hash));
        rejected(() -> UpdateTrust.copy(new ByteArrayInputStream(blob), file, 4, hash));
        rejected(() -> UpdateTrust.copy(new ByteArrayInputStream(blob), file, 3, pin));
        require(!file.exists());
        require(UpdateTrust.allowed("https://release-assets.githubusercontent.com/path?signature=example"));
        require(!UpdateTrust.allowed("http://github.com/path"));
        require(!UpdateTrust.allowed("https://github.com.evil.example/path"));
        require(!UpdateTrust.allowed("https://evil.example@github.com/path"));
        require(!UpdateTrust.allowed("https://github.com:8099/path"));
    }
}
