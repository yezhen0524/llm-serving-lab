import com.sun.net.httpserver.*;
import java.io.*;
import java.net.*;
import java.net.http.*;
import java.time.Duration;
import java.util.concurrent.*;

/** Local JDK 21 streaming proxy baseline; one fixed upstream, no public exposure. */
public class Gateway {
    private static final int MAX_BODY = 1024 * 1024;
    private final HttpClient client = HttpClient.newBuilder().version(HttpClient.Version.HTTP_1_1).connectTimeout(Duration.ofSeconds(5)).build();
    private final URI upstream;
    private final Semaphore outstanding, active;
    private final long waitMs, idleMs;
    private final ExecutorService readers = Executors.newVirtualThreadPerTaskExecutor();

    Gateway(URI upstream, int running, int pending, long waitMs, long idleMs) {
        if (running < 1 || pending < 0 || waitMs < 1 || idleMs < 1) throw new IllegalArgumentException("invalid limits");
        if (!"http".equals(upstream.getScheme()) || !"127.0.0.1".equals(upstream.getHost()) || upstream.getUserInfo() != null || upstream.getPort() < 1 || !"/v1/chat/completions".equals(upstream.getPath()) || upstream.getQuery() != null || upstream.getFragment() != null) throw new IllegalArgumentException("loopback HTTP chat endpoint required");
        this.upstream = upstream; this.waitMs = waitMs; this.idleMs = idleMs;
        outstanding = new Semaphore(Math.addExact(running, pending)); active = new Semaphore(running, true);
    }

    private static void reply(HttpExchange e, int status, String msg) throws IOException {
        byte[] bytes = msg.getBytes(java.nio.charset.StandardCharsets.UTF_8);
        e.getResponseHeaders().set("Content-Type", "text/plain; charset=utf-8");
        e.sendResponseHeaders(status, bytes.length);
        e.getResponseBody().write(bytes);
    }

    /** Bound each upstream read after headers; never retry a partial stream. */
    private int readWithDeadline(InputStream in, byte[] buf) throws IOException, InterruptedException {
        Future<Integer> read = readers.submit(() -> in.read(buf));
        try {
            return read.get(idleMs, TimeUnit.MILLISECONDS);
        } catch (TimeoutException ex) {
            read.cancel(true);
            throw new IOException("upstream read deadline exceeded", ex);
        } catch (ExecutionException ex) {
            throw new IOException("upstream read failed", ex.getCause());
        } catch (InterruptedException ex) {
            read.cancel(true);
            throw ex;
        }
    }

    void handle(HttpExchange e) throws IOException {
        boolean admitted = false, running = false, headersSent = false;
        try {
            if (!e.getRequestURI().getPath().equals("/v1/chat/completions")) { reply(e,404,"not found"); return; }
            if (!e.getRequestMethod().equals("POST")) { reply(e,405,"POST required"); return; }
            if (!(admitted = outstanding.tryAcquire())) { reply(e,429,"queue full"); return; }
            if (!(running = active.tryAcquire(waitMs, TimeUnit.MILLISECONDS))) { reply(e,503,"queue timeout"); return; }
            byte[] body = e.getRequestBody().readNBytes(MAX_BODY + 1);
            if (body.length > MAX_BODY) { reply(e,413,"body too large"); return; }
            HttpRequest req = HttpRequest.newBuilder(upstream).timeout(Duration.ofSeconds(30))
                .header("Content-Type","application/json").POST(HttpRequest.BodyPublishers.ofByteArray(body)).build();
            HttpResponse<InputStream> res = client.send(req, HttpResponse.BodyHandlers.ofInputStream());
            try (InputStream input = res.body()) {
                e.getResponseHeaders().set("Content-Type", res.headers().firstValue("Content-Type").orElse("application/octet-stream"));
                res.headers().firstValue("Retry-After").ifPresent(v -> e.getResponseHeaders().set("Retry-After", v));
                e.sendResponseHeaders(res.statusCode(), 0); headersSent = true;
                byte[] buf = new byte[8192]; int n;
                while ((n = readWithDeadline(input, buf)) != -1) { e.getResponseBody().write(buf,0,n); e.getResponseBody().flush(); }
            }
        } catch (InterruptedException ex) {
            Thread.currentThread().interrupt(); if (!headersSent) reply(e,503,"interrupted");
        } catch (IOException ex) {
            if (!headersSent) reply(e,502,"upstream unavailable");
        } finally {
            try { e.close(); } finally { if (running) active.release(); if (admitted) outstanding.release(); }
        }
    }

    public static void main(String[] args) throws IOException {
        if (args.length != 5 && args.length != 6) throw new IllegalArgumentException("port upstream-url max-active max-pending queue-ms [read-idle-ms]");
        Gateway g = new Gateway(URI.create(args[1]), Integer.parseInt(args[2]), Integer.parseInt(args[3]), Long.parseLong(args[4]), args.length == 6 ? Long.parseLong(args[5]) : 30000);
        HttpServer server = HttpServer.create(new InetSocketAddress("127.0.0.1",Integer.parseInt(args[0])), 64);
        server.setExecutor(Executors.newVirtualThreadPerTaskExecutor());
        server.createContext("/healthz", e -> { try { reply(e,200,"ok"); } finally { e.close(); } });
        server.createContext("/v1/chat/completions", g::handle);
        server.start();
    }
}
