import java.io.File;
import java.nio.charset.StandardCharsets;
import java.security.KeyStore;
import java.security.MessageDigest;
import java.security.PrivateKey;
import java.security.Signature;
import java.util.HexFormat;

// Run with JDK 17 in the existing release job. No key material in arguments or files.
class SignUpdate {
    public static void main(String[] args) throws Exception {
        KeyStore store = KeyStore.getInstance(new File(System.getenv("KEYSTORE_PATH")),
                System.getenv("KEYSTORE_PASSWORD").toCharArray());
        String alias = System.getenv("KEY_ALIAS");
        var cert = store.getCertificate(alias);
        byte[] hash = MessageDigest.getInstance("SHA-256").digest(cert.getEncoded());
        if (!HexFormat.of().formatHex(hash).equals(args[0])) {
            throw new SecurityException("Unexpected release certificate");
        }
        PrivateKey key = (PrivateKey) store.getKey(alias, System.getenv("KEY_PASSWORD").toCharArray());
        byte[] payload = System.in.readAllBytes();
        byte[] context = "NextRole update v1\n".getBytes(StandardCharsets.UTF_8);
        Signature rsa = Signature.getInstance("SHA256withRSA");
        rsa.initSign(key);
        rsa.update(context);
        rsa.update(payload);
        byte[] signature = rsa.sign();
        rsa.initVerify(cert);
        rsa.update(context);
        rsa.update(payload);
        if (!rsa.verify(signature)) throw new SecurityException("Signing check failed");
        System.out.write(signature);
        System.out.flush();
    }
}
