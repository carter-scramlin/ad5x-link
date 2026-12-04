"""Run real JDK tests for Android's platform-independent transport boundary."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
JAVA = Path(os.environ.get('JAVA_HOME', '/opt/data/profiles/ada/tools/android/jdk/jdk-21.0.13.1+2')) / 'bin'
SRC = ROOT / 'apps/android/src/link/ad5x'

class NativePolicyTests(unittest.TestCase):
    def run_java(self, code, *sources):
        with tempfile.TemporaryDirectory(prefix='android-test-') as out:
            test = Path(out) / 'Check.java'
            test.write_text(code)
            subprocess.run([str(JAVA/'javac'), '-d', out, *[str(SRC/s) for s in sources], str(test)], check=True, capture_output=True)
            subprocess.run([str(JAVA/'java'), '-ea', '-cp', out, 'Check'], check=True, capture_output=True, timeout=15)

    def test_credential_generation_fences_delayed_work(self):
        self.assertTrue((SRC/'SessionFence.java').exists(), 'credential generation fence is missing')
        self.run_java(r'''
import link.ad5x.SessionFence;
import java.util.concurrent.*;
public class Check {
 public static void main(String[] args) throws Exception {
  java.util.concurrent.atomic.AtomicReference<Throwable> failure=new java.util.concurrent.atomic.AtomicReference<>();
  Thread.setDefaultUncaughtExceptionHandler((thread,error)->failure.set(error));
  SessionFence fence = new SessionFence();
  String[] vault = {""};
  for(String event : new String[]{"new verification", "origin change", "forget", "reconfigure", "destroy"}) {
   long old = fence.begin();
   CountDownLatch delayed = new CountDownLatch(1);
   Thread worker = new Thread(() -> {try {delayed.await(); assert !fence.commit(old, () -> vault[0]="stale");} catch(Exception e){throw new RuntimeException(e);}});
   worker.start();
   String expected;
   if(event.equals("new verification")) {
    long current = fence.begin();
    assert fence.commit(current, () -> vault[0]="new-token");expected="new-token";
   } else if(event.equals("origin change")||event.equals("forget")) {
    fence.invalidate(() -> vault[0]="");expected="";
   } else {fence.begin();expected=vault[0];}
   delayed.countDown(); worker.join(); assert vault[0].equals(expected) : event;
  }
  long generation = fence.begin();
  CountDownLatch writing = new CountDownLatch(1), finish = new CountDownLatch(1);
  Thread writer = new Thread(() -> {try {fence.commit(generation, () -> {writing.countDown(); finish.await();vault[0]="saved";});}catch(Exception e){throw new RuntimeException(e);}});
  writer.start(); writing.await();
  Thread forget = new Thread(() -> {try {fence.invalidate(() -> vault[0]="");}catch(Exception e){throw new RuntimeException(e);}});
  forget.start(); finish.countDown();writer.join();forget.join();
  assert vault[0].isEmpty() : "forget must serialize with vault write";
  assert !fence.commit(generation, () -> vault[0]="resurrected");
  assert failure.get()==null : failure.get();
 }
}
''', 'SessionFence.java')

    def test_activity_uses_atomic_fence_for_both_credential_flows(self):
        activity = (SRC/'MainActivity.java').read_text()
        self.assertIn('credentials.commit(generation, () -> vault.put(origin,secret))', activity)
        self.assertIn('credentials.commit(generation, () -> vault.put(origin,approved.getString("token")))', activity)
        self.assertIn('private void forgetToken()', activity)
        self.assertIn('credentials.invalidate(() -> vault.clear())', activity)
        self.assertIn('credentials.current(generation)', activity)
        self.assertIn('onDestroy(){credentials.begin();', activity)

    def test_native_deadline_trickle_upload_abort_and_queue_recovery(self):
        self.assertTrue((SRC/'NativeRequests.java').exists(), 'native cancellation/deadline registry is missing')
        import socket
        host = socket.gethostbyname(socket.gethostname())
        self.run_java(r'''
import link.ad5x.*;
import java.net.*;
import java.io.*;
import java.util.concurrent.*;
import java.util.concurrent.atomic.*;
import com.sun.net.httpserver.*;
public class Check {
 static void require(boolean b, String why) {if(!b)throw new AssertionError(why);}
 public static void main(String[] args) throws Exception {
  HttpServer server=HttpServer.create(new InetSocketAddress("0.0.0.0",0),0);
  ExecutorService handlers=Executors.newCachedThreadPool();server.setExecutor(handlers);
  CountDownLatch uploads=new CountDownLatch(2), deadlineUploads=new CountDownLatch(2), release=new CountDownLatch(1);
  CountDownLatch trickles=new CountDownLatch(3);
  AtomicInteger queuedHits=new AtomicInteger();
  server.createContext("/api/v1/", e -> {
   try {
    String path=e.getRequestURI().getPath();
    if(path.endsWith("upload")){uploads.countDown();if(path.endsWith("deadline-upload"))deadlineUploads.countDown();release.await(6,TimeUnit.SECONDS);}
    if(path.endsWith("queued"))queuedHits.incrementAndGet();
    if(path.endsWith("trickle")){
     trickles.countDown();
     e.sendResponseHeaders(200,0);
     for(int n=0;n<120;n++){e.getResponseBody().write('x');e.getResponseBody().flush();Thread.sleep(20);}
    } else {e.sendResponseHeaders(200,2);e.getResponseBody().write(new byte[]{'o','k'});}
   }catch(Exception expected){}finally{e.close();}
  });server.start();
  ThreadPoolExecutor pool=new ThreadPoolExecutor(2,2,0,TimeUnit.MILLISECONDS,new ArrayBlockingQueue<>(4));
  NativeRequests requests=new NativeRequests(pool);
  String origin="http://HOST:"+server.getAddress().getPort();
  AtomicInteger stale=new AtomicInteger();
  try {
   String session=requests.newSession();
   CountDownLatch deadline=new CountDownLatch(1);
   long start=System.nanoTime();
   requests.submit(session,1,180, call -> Transport.request(origin,true,"/api/v1/trickle","GET","test","",new byte[0],call), (r,error)->{require(error!=null,"trickle accepted");deadline.countDown();});
   require(deadline.await(1200,TimeUnit.MILLISECONDS),"trickle deadline missing");
   require(TimeUnit.NANOSECONDS.toMillis(System.nanoTime()-start)<1200,"deadline too slow");
   // Occupy both workers with fixed-length streaming uploads to non-reading peers.
   byte[] body=new byte[8*1024*1024];
   for(int id=2;id<=3;id++) requests.submit(session,id,3000, call -> Transport.request(origin,true,"/api/v1/upload","POST","test","application/octet-stream",body,call),(r,error)->stale.incrementAndGet());
   require(uploads.await(1200,TimeUnit.MILLISECONDS),"uploads did not start");
   CountDownLatch queuedDeadline=new CountDownLatch(1);
   requests.submit(session,4,100, call -> Transport.request(origin,true,"/api/v1/queued","GET","test","",new byte[0],call),(r,error)->queuedDeadline.countDown());
   require(queuedDeadline.await(800,TimeUnit.MILLISECONDS),"queue time excluded from deadline");
   require(queuedHits.get()==0,"expired queued request was sent");
   for(int id=5;id<=8;id++)requests.submit(session,id,3000,call -> Transport.request(origin,true,"/api/v1/queued","GET","test","",new byte[0],call),(r,error)->stale.incrementAndGet());
   require(pool.getQueue().size()==4,"queue capacity changed");
   CountDownLatch overload=new CountDownLatch(1);
   requests.submit(session,99,3000,call -> Transport.request(origin,true,"/api/v1/queued","GET","test","",new byte[0],call),
    (r,error)->{require(error!=null&&error.contains("Too many"),"overload was not rejected");overload.countDown();});
   require(overload.await(200,TimeUnit.MILLISECONDS),"seventh request was accepted");
   require(requests.pendingCount()==6,"rejected request leaked a slot");
   requests.cancel(session,5);
   require(pool.getQueue().size()==3,"canceled future occupies pending slot");
   for(int id=6;id<=8;id++)requests.cancel(session,id);
   long abort=System.nanoTime();requests.cancel(session,2);requests.cancel(session,3);
   String fresh=requests.newSession();
   requests.cancel(session,1); // Old page cannot cancel a reused id in the new page.
   CountDownLatch recovered=new CountDownLatch(1);
   requests.submit(fresh,1,800,call -> Transport.request(origin,true,"/api/v1/ok","GET","test","",new byte[0],call),(r,error)->{require(error==null&&r.status==200,"recovery failed: "+error);recovered.countDown();});
   requests.cancel(session,1);
   require(recovered.await(1200,TimeUnit.MILLISECONDS),"workers not released after abort");
   require(TimeUnit.NANOSECONDS.toMillis(System.nanoTime()-abort)<1500,"abort blocked");
   require(stale.get()==0,"old session delivered a response");
   // Scheduled deadlines (not explicit abort) must also tear down blocked uploads.
   CountDownLatch uploadTimeouts=new CountDownLatch(2);
   for(int id=9;id<=10;id++) requests.submit(fresh,id,250,
    call -> Transport.request(origin,true,"/api/v1/deadline-upload","POST","test","application/octet-stream",body,call),
    (r,error)->{require(error!=null,"blocked upload succeeded");uploadTimeouts.countDown();});
   require(deadlineUploads.await(1000,TimeUnit.MILLISECONDS),"deadline uploads did not start");
   require(uploadTimeouts.await(1200,TimeUnit.MILLISECONDS),"blocked upload deadline missing");
   CountDownLatch deadlineRecovery=new CountDownLatch(1);
   requests.submit(fresh,11,800,call -> Transport.request(origin,true,"/api/v1/ok","GET","test","",new byte[0],call),
    (r,error)->{require(error==null&&r.status==200,"deadline recovery failed");deadlineRecovery.countDown();});
   require(deadlineRecovery.await(1200,TimeUnit.MILLISECONDS),"deadline did not free upload workers");
   for(int id=12;id<=13;id++)requests.submit(fresh,id,3000,
    call -> Transport.request(origin,true,"/api/v1/trickle","GET","test","",new byte[0],call),(r,error)->stale.incrementAndGet());
   require(trickles.await(1000,TimeUnit.MILLISECONDS),"session-reset trickles did not start");
   String finalSession=requests.newSession();
   CountDownLatch sessionRecovery=new CountDownLatch(1);
   requests.submit(finalSession,1,800,call -> Transport.request(origin,true,"/api/v1/ok","GET","test","",new byte[0],call),
    (r,error)->{require(error==null&&r.status==200,"session recovery failed");sessionRecovery.countDown();});
   requests.cancel(fresh,1);
   require(sessionRecovery.await(1200,TimeUnit.MILLISECONDS),"session reset did not release workers");
   require(stale.get()==0,"invalidated active session delivered a response");
   require(requests.pendingCount()==0,"inflight entries leaked");
   require(pool.getQueue().isEmpty(),"queue leaked");
  } finally {requests.close();pool.shutdownNow();release.countDown();server.stop(0);handlers.shutdownNow();}
 }
}
'''.replace('HOST',host), 'ServerPolicy.java', 'Transport.java', 'NativeRequests.java')

    def test_cancel_disconnects_connection_that_connects_after_initial_cancel(self):
        self.run_java(r'''
import link.ad5x.Transport;
import java.net.*;
import java.lang.reflect.*;
import java.util.concurrent.*;
public class Check {
 static class LateConnection extends HttpURLConnection {
  volatile boolean connectedAfterCancel;
  CountDownLatch closed=new CountDownLatch(1);
  LateConnection() throws Exception {super(new URL("https://unused.invalid"));}
  public void connect(){connectedAfterCancel=true;}
  public void disconnect(){if(connectedAfterCancel)closed.countDown();}
  public boolean usingProxy(){return false;}
 }
 public static void main(String[] args) throws Exception {
  Transport.Call call=new Transport.Call(1000);
  LateConnection connection=new LateConnection();
  Method attach=Transport.Call.class.getDeclaredMethod("attach",HttpURLConnection.class);attach.setAccessible(true);
  Method detach=Transport.Call.class.getDeclaredMethod("detach");detach.setAccessible(true);
  attach.invoke(call,connection);
  try {
   // Models cancellation between the final check and getOutputStream/getResponseCode.
   call.cancel();connection.connect();
   assert connection.closed.await(500,TimeUnit.MILLISECONDS) : "late connect survived cancellation";
  } finally {detach.invoke(call);}
 }
}
''', 'ServerPolicy.java', 'Transport.java')

    def test_activity_bridge_uses_session_bound_native_registry(self):
        activity = (SRC/'MainActivity.java').read_text()
        for contract in ['requests.submit(identity,id,Transport.DEADLINE_MS',
                         'requests.cancel(identity,id)', 'requests.endSession()',
                         'onPageStarted', 'requests.newSession()',
                         'requests.current(identity)', '@JavascriptInterface public String session()']:
            self.assertIn(contract, activity)

    def test_origin_and_request_confinement(self):
        self.assertTrue((SRC/'ServerPolicy.java').exists(), 'native server confinement is not implemented')
        self.run_java('''
import link.ad5x.ServerPolicy;
public class Check {
 static void reject(String s, boolean lan) { try {ServerPolicy.origin(s,lan); throw new AssertionError(s);} catch(IllegalArgumentException expected){} }
 static void pathReject(String s) { try {ServerPolicy.target("https://home.example",s); throw new AssertionError(s);}catch(IllegalArgumentException expected){} }
 public static void main(String[] args) {
  assert ServerPolicy.origin("https://home.example:8443",false).equals("https://home.example:8443");
  assert ServerPolicy.origin("http://192.168.1.7:8765",true).equals("http://192.168.1.7:8765");
  assert ServerPolicy.origin("http://172.16.0.1",true).equals("http://172.16.0.1");
  assert ServerPolicy.origin("http://10.0.0.2",true).equals("http://10.0.0.2");
  for(String s:new String[]{"http://192.168.1.7", "http://8.8.8.8", "http://172.32.0.1", "http://home.local", "http://127.0.0.1", "https://user:pass@home.example", "https://home.example/path", "https://home.example?token=1", "https://home.example#x", "file:///data/secret", "https://home.example/", "https://home.example:0", "http://010.0.0.1", "https://home.example:65536"}) reject(s,false);
  for(String s:new String[]{"http://8.8.8.8", "http://172.32.0.1", "http://home.local", "http://127.0.0.1", "http://010.0.0.1"}) reject(s,true);
  assert ServerPolicy.target("https://home.example","/api/v1/projects").toString().equals("https://home.example/api/v1/projects");
  for(String s:new String[]{"https://evil.test/api/v1", "//evil.test", "/api/v1/../../secret", "/api/v1/%2e%2e/secret", "/api/v1/projects?token=secret", "/api/v1/projects#x", "/api/v1x/projects", "/api/v1/\\\\evil", "/api/v1/%252e%252e/secret"}) pathReject(s);
  System.out.println("origin confinement passed");
 }
}
''', 'ServerPolicy.java')

    def test_real_transport_refuses_redirects_and_bounds_responses(self):
        self.assertTrue((SRC/'Transport.java').exists(), 'native nonredirecting transport is not implemented')
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        import threading
        import socket
        seen = []
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append((self.path, self.headers.get('Authorization')))
                self.send_response(302 if self.path.endswith('redirect') else 200)
                if self.path.endswith('redirect'):
                    self.send_header('Location', '/api/v1/stolen')
                self.end_headers()
                try:
                    self.wfile.write(b'x' * (2100000 if self.path.endswith('huge') else 2))
                except (BrokenPipeError, ConnectionResetError):
                    pass
            def log_message(self, *args):
                pass
        server = ThreadingHTTPServer(('0.0.0.0', 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        host = socket.gethostbyname(socket.gethostname())
        try:
            self.run_java('''
import link.ad5x.Transport;
public class Check {
 public static void main(String[] args) throws Exception {
  String origin = "http://HOST:PORT";
  Transport.Result r = Transport.request(origin,true,"/api/v1/ok","GET","test-secret","",new byte[0]);
  assert r.status == 200;
  assert r.body.length == 2;
  try {Transport.request(origin,true,"/api/v1/redirect","GET","test-secret","",new byte[0]); throw new AssertionError("redirect accepted");}catch(java.io.IOException expected){}
  try {Transport.request(origin,true,"/api/v1/huge","GET","test-secret","",new byte[0]); throw new AssertionError("oversized response accepted");}catch(java.io.IOException expected){}
  try {Transport.request(origin,true,"/api/v1/ok","CONNECT","test-secret","",new byte[0]); throw new AssertionError("CONNECT accepted");}catch(IllegalArgumentException expected){}
 }
}
'''.replace('HOST', host).replace('PORT', str(server.server_port)), 'ServerPolicy.java', 'Transport.java')
            self.assertEqual(seen, [('/api/v1/ok','Bearer test-secret'),('/api/v1/redirect','Bearer test-secret'),('/api/v1/huge','Bearer test-secret')])
        finally:
            server.shutdown()
            server.server_close()

    def test_android_shell_security_contract(self):
        import xml.etree.ElementTree as ET
        manifest = ROOT/'apps/android/AndroidManifest.xml'
        self.assertTrue(manifest.exists(), 'Android shell manifest is not implemented')
        root = ET.parse(manifest).getroot()
        ns = '{http://schemas.android.com/apk/res/android}'
        app = root.find('application')
        self.assertEqual(app.get(ns+'allowBackup'),'false')
        self.assertEqual(app.get(ns+'debuggable'),'false')
        permissions = [p.get(ns+'name') for p in root.findall('uses-permission')]
        self.assertEqual(permissions, ['android.permission.INTERNET'])
        activity = (SRC/'MainActivity.java').read_text()
        for boundary in ['setAllowFileAccess(false)', 'setAllowContentAccess(false)', 'setBlockNetworkLoads(true)', 'setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW)', 'onShowFileChooser', 'ACTION_OPEN_DOCUMENT', 'shouldInterceptRequest', 'shouldOverrideUrlLoading']:
            self.assertIn(boundary, activity)
        vault = (SRC/'TokenVault.java').read_text()
        for primitive in ['AndroidKeyStore','AES/GCM/NoPadding','updateAAD','setUserAuthenticationRequired(false)']:
            self.assertIn(primitive, vault)

if __name__ == '__main__':
    unittest.main()
