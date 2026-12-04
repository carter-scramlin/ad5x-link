package link.ad5x;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.IOException;
import java.net.HttpURLConnection;

/** Native transport exclusively owns bearer injection; it never follows redirects or accepts cookies. */
public final class Transport {
    public static final int MAX_BODY = 32 * 1024 * 1024 + 65536;
    public static final int MAX_RESPONSE = 2 * 1024 * 1024;
    public static final class Result {
        public final int status;
        public final byte[] body;
        public final String contentType;
        Result(int status, byte[] body, String type) {
            this.status=status; this.body=body; this.contentType=type;
        }
    }
    public static final long DEADLINE_MS=40000;
    private static final java.util.concurrent.ScheduledThreadPoolExecutor CLOCK=new java.util.concurrent.ScheduledThreadPoolExecutor(2, r -> {
        Thread t=new Thread(r,"ad5x-transport-deadline");t.setDaemon(true);return t;
    });
    static { CLOCK.setRemoveOnCancelPolicy(true); }
    public static final class Call {
        private final long deadline;
        private volatile boolean canceled;
        private HttpURLConnection connection;
        private java.util.concurrent.ScheduledFuture<?> watchdog;
        public Call(long timeoutMs) {deadline=System.nanoTime()+java.util.concurrent.TimeUnit.MILLISECONDS.toNanos(Math.max(1,timeoutMs));}
        public void check() throws IOException {
            if(canceled||Thread.currentThread().isInterrupted()||System.nanoTime()>=deadline)throw new IOException("Native request canceled or timed out.");
        }
        private synchronized void attach(HttpURLConnection value) throws IOException {
            check();connection=value;
            // disconnect() before connect() may be a no-op. Keep cancellation armed until
            // the worker detaches, closing a socket opened after the initial cancel raced.
            watchdog=CLOCK.scheduleWithFixedDelay(() -> {
                if(canceled||System.nanoTime()>=deadline)cancel();
            },0,25,java.util.concurrent.TimeUnit.MILLISECONDS);
        }
        private synchronized void detach() {
            connection=null;
            if(watchdog!=null)watchdog.cancel(false);
        }
        public void cancel() {
            HttpURLConnection value;
            synchronized(this){canceled=true;value=connection;}
            if(value!=null)value.disconnect();
        }
    }
    private Transport() {}
    public static Result request(String origin, boolean lan, String path, String method,
                                 String token, String contentType, byte[] body) throws IOException {
        return request(origin,lan,path,method,token,contentType,body,new Call(DEADLINE_MS));
    }
    public static Result request(String origin, boolean lan, String path, String method,
                                 String token, String contentType, byte[] body, Call call) throws IOException {
        call.check();
        ServerPolicy.origin(origin,lan);
        if (!method.matches("GET|POST|PUT|PATCH|DELETE") || body.length > MAX_BODY
                || token.contains("\r") || token.contains("\n")
                || contentType.contains("\r") || contentType.contains("\n"))
            throw new IllegalArgumentException("Unsupported request.");
        HttpURLConnection connection = (HttpURLConnection) ServerPolicy.target(origin,path).toURL().openConnection();
        call.attach(connection);
        try {
            connection.setInstanceFollowRedirects(false);
            connection.setConnectTimeout(10000);
            connection.setReadTimeout(20000);
            connection.setUseCaches(false);
            connection.setRequestMethod(method);
            connection.setRequestProperty("Accept", "application/json");
            if (!token.isEmpty()) connection.setRequestProperty("Authorization", "Bearer " + token);
            if (body.length > 0) {
                connection.setDoOutput(true);
                connection.setFixedLengthStreamingMode(body.length);
                connection.setRequestProperty("Content-Type", contentType);
                try(java.io.OutputStream stream = connection.getOutputStream()) {
                    for(int offset=0;offset<body.length;offset+=8192){call.check();stream.write(body,offset,Math.min(8192,body.length-offset));}
                }
            }
            call.check();
            int status = connection.getResponseCode();
            if (status >= 300 && status < 400) throw new IOException("Server redirect refused. Configure the direct API origin.");
            if (connection.getContentLengthLong() > MAX_RESPONSE) throw new IOException("Response too large.");
            InputStream input = status >= 400 ? connection.getErrorStream() : connection.getInputStream();
            ByteArrayOutputStream output = new ByteArrayOutputStream();
            if (input != null) try (InputStream stream = input) {
                byte[] buffer = new byte[8192]; int count;
                while ((count=stream.read(buffer)) != -1) {
                    call.check();
                    if (output.size()+count > MAX_RESPONSE) throw new IOException("Response too large.");
                    output.write(buffer,0,count);
                }
            }
            call.check();
            String type=connection.getContentType();
            return new Result(status,output.toByteArray(),type == null ? "application/json" : type);
        } finally { call.detach();connection.disconnect(); }
    }
}
