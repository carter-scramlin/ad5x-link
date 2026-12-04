package link.ad5x;

import java.net.URI;

/** No DNS lookup for cleartext: only canonical private IPv4 literals are eligible. */
public final class ServerPolicy {
    private ServerPolicy() {}
    public static String origin(String text, boolean allowLan) {
        try {
            URI uri = new URI(text);
            String scheme = uri.getScheme(), host = uri.getHost();
            if (host == null || uri.getRawUserInfo() != null || uri.getRawQuery() != null
                    || uri.getRawFragment() != null || !"".equals(uri.getRawPath())
                    || uri.getPort() == 0 || uri.getPort() > 65535 || text.matches(".*[\\s\\\\].*"))
                throw new IllegalArgumentException("Enter an origin only: scheme://host[:port]");
            if (!"https".equals(scheme) && !("http".equals(scheme) && allowLan && privateIPv4(host)))
                throw new IllegalArgumentException("HTTPS required; HTTP requires explicit approval and a private IPv4 address.");
            return uri.toASCIIString();
        } catch (java.net.URISyntaxException e) {
            throw new IllegalArgumentException("Invalid server origin.");
        }
    }
    private static boolean privateIPv4(String host) {
        String[] parts = host.split("\\.", -1);
        if (parts.length != 4) return false;
        int[] a = new int[4];
        for (int i=0; i<4; i++) {
            if (!parts[i].matches("0|[1-9][0-9]{0,2}")) return false;
            a[i] = Integer.parseInt(parts[i]);
            if (a[i] > 255) return false;
        }
        return a[0] == 10 || a[0] == 192 && a[1] == 168 || a[0] == 172 && a[1] >= 16 && a[1] <= 31;
    }
    public static URI target(String origin, String path) {
        // Queries (including bearer leaks), fragments, escaping and encoded separators are unnecessary
        // for the current shared UI contract. Add narrowly tested support when that contract changes.
        if (!path.startsWith("/api/v1/") || path.contains("..") || path.contains("%")
                || path.contains("?") || path.contains("#") || path.contains("\\")
                || !path.matches("/api/v1/[A-Za-z0-9_./-]+"))
            throw new IllegalArgumentException("Only relative versioned API paths are allowed.");
        return URI.create(origin + path);
    }
}
