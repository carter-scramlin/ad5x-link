package link.ad5x;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.content.SharedPreferences;
import android.database.Cursor;
import android.net.Uri;
import android.os.Bundle;
import android.provider.OpenableColumns;
import android.text.InputType;
import android.util.Base64;
import android.webkit.*;
import android.widget.*;
import android.view.View;
import org.json.JSONObject;
import org.json.JSONArray;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.Collections;
import java.util.concurrent.*;
import java.util.concurrent.atomic.AtomicBoolean;

/** Local, bundled React UI. Remote servers supply JSON only and can never supply executable pages. */
public final class MainActivity extends Activity {
    private static final String LOCAL="https://appassets.androidplatform.net";
    private static final int FILE_REQUEST=42, MAX_IMPORT=8*1024*1024;
    private final ThreadPoolExecutor io=new ThreadPoolExecutor(2,2,30,TimeUnit.SECONDS,new ArrayBlockingQueue<>(4));
    private final NativeRequests requests=new NativeRequests(io);
    private volatile String pageSession="";
    private SharedPreferences settings;
    private TokenVault vault;
    private volatile WebView web;
    private ValueCallback<Uri[]> fileCallback;
    private Uri sharedFile;
    private Button sharedButton;
    private volatile boolean alive=true;
    private final SessionFence credentials=new SessionFence();
    private AtomicBoolean pairing;

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        settings=getSharedPreferences("server",MODE_PRIVATE);vault=new TokenVault(this);
        receiveShare(getIntent());
        String origin=settings.getString("origin","");
        try { if(!origin.isEmpty()&&!vault.get(origin).isEmpty()){showWorkspace();return;} }
        catch(Exception ignored){vault.clear();}
        showSettings();
    }
    @Override protected void onNewIntent(Intent intent){super.onNewIntent(intent);receiveShare(intent);if(sharedButton!=null)sharedButton.setVisibility(sharedFile==null?View.GONE:View.VISIBLE);}
    private void receiveShare(Intent intent){
        if(Intent.ACTION_SEND.equals(intent.getAction())){
            Uri uri=intent.getParcelableExtra(Intent.EXTRA_STREAM);
            if(uri!=null&&"content".equals(uri.getScheme()))sharedFile=uri;
        }
    }
    private LinearLayout column(){
        LinearLayout layout=new LinearLayout(this);layout.setOrientation(LinearLayout.VERTICAL);layout.setPadding(24,16,24,16);return layout;
    }
    private TextView text(String value){TextView view=new TextView(this);view.setText(value);view.setPadding(0,12,0,12);return view;}
    private void message(String value){if(alive)new AlertDialog.Builder(this).setMessage(value).setPositiveButton("OK",null).show();}
    private void destroyWeb(){pageSession="";requests.endSession();if(fileCallback!=null){fileCallback.onReceiveValue(null);fileCallback=null;}if(web!=null){web.removeJavascriptInterface("Ad5xNative");web.stopLoading();web.destroy();web=null;}}
    private void showSettings(){
        credentials.begin();
        if(pairing!=null)pairing.set(false);
        destroyWeb();sharedButton=null;
        LinearLayout layout=column();
        layout.addView(text("AD5X Link · Connect your server"));
        layout.addView(text("Enter the direct application API origin, not the printer or an Umbrel login page. HTTPS is recommended. No credentials are sent to a redirected URL."));
        EditText originInput=new EditText(this);originInput.setHint("https://server.example:8765");originInput.setSingleLine(true);originInput.setInputType(InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_VARIATION_URI);originInput.setText(settings.getString("origin",""));layout.addView(originInput);
        CheckBox lan=new CheckBox(this);lan.setText("I approve unencrypted HTTP to this private LAN IPv4 server. Pairing and files may be visible on this network.");lan.setChecked(settings.getBoolean("lan",false));layout.addView(lan);
        Button pair=new Button(this);pair.setText("Pair with server approval");layout.addView(pair);
        pair.setOnClickListener(v->{String origin=saveOrigin(originInput.getText().toString().trim(),lan.isChecked());if(origin!=null)beginPairing(origin,lan.isChecked());});
        Button paste=new Button(this);paste.setText("Use scoped application token");layout.addView(paste);
        paste.setOnClickListener(v->{String origin=saveOrigin(originInput.getText().toString().trim(),lan.isChecked());if(origin!=null)pasteToken(origin,lan.isChecked());});
        layout.addView(text("Tokens are encrypted with Android Keystore, never stored in the browser or backup. Printer credentials stay on the server. This development APK has no background notifications or QR scanner."));
        ScrollView scroll=new ScrollView(this);scroll.addView(layout);setContentView(scroll);
    }
    private String saveOrigin(String input,boolean lan){
        try {
            String origin=ServerPolicy.origin(input,lan);
            String old=settings.getString("origin","");
            credentials.invalidate(() -> {
                if(!origin.equals(old))vault.clear();
                if(!settings.edit().putString("origin",origin).putBoolean("lan",lan).commit())throw new IOException();
            });
            return origin;
        }catch(Exception e){message("Invalid origin. Use HTTPS with no path, query, credentials or trailing slash. Approved HTTP requires a canonical 10.x, 172.16–31.x or 192.168.x IPv4 address.");return null;}
    }
    private void pasteToken(String origin,boolean lan){
        final long dialogGeneration=credentials.begin();
        EditText token=new EditText(this);token.setInputType(InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_VARIATION_PASSWORD);token.setSingleLine(true);token.setHint("Scoped application token");token.setImportantForAutofill(View.IMPORTANT_FOR_AUTOFILL_NO);
        AlertDialog dialog=new AlertDialog.Builder(this).setTitle("Application token (not printer password)").setView(token).setPositiveButton("Verify and save",null).setNegativeButton("Cancel",null).create();
        dialog.setOnShowListener(d->dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v->{
            String secret=token.getText().toString().trim();if(secret.isEmpty())return;
            if(!alive||!credentials.current(dialogGeneration))return;
            token.setText("");dialog.dismiss();
            final long generation=credentials.begin();
            io.execute(()->{
                try {
                    Transport.Result result=Transport.request(origin,lan,"/api/v1/printers/ad5x/status","GET",secret,"",new byte[0]);
                    if(result.status!=200)throw new IOException();
                    JSONObject object=new JSONObject(new String(result.body,StandardCharsets.UTF_8));
                    if(!object.has("mode")||!object.has("slots"))throw new IOException();
                    if(!credentials.commit(generation, () -> vault.put(origin,secret)))return;
                    runOnUiThread(()->{if(alive&&credentials.current(generation))showWorkspace();});
                }catch(Exception e){runOnUiThread(()->{if(credentials.current(generation))message("Token verification failed. Check the direct API address, app token and printer:read scope. Redirects and untrusted TLS certificates are refused.");});}
            });
        }));dialog.show();
    }
    private void beginPairing(String origin,boolean lan){
        final long generation=credentials.begin();
        if(pairing!=null)pairing.set(false);
        AtomicBoolean active=new AtomicBoolean(true);pairing=active;
        TextView status=text("Requesting a five-minute pairing code…");
        AlertDialog dialog=new AlertDialog.Builder(this).setTitle("Approve on your trusted server session").setView(status).setNegativeButton("Cancel",null).create();
        dialog.setOnDismissListener(d->{
            try{credentials.commit(generation, () -> {active.set(false);credentials.begin();});}catch(Exception ignored){}
            active.set(false);
        });dialog.show();
        io.execute(()->{
            try {
                JSONObject body=new JSONObject().put("name","AD5X Link Android").put("scopes",new JSONArray().put("printer:read").put("projects:read").put("projects:write"));
                Transport.Result created=Transport.request(origin,lan,"/api/v1/pairing","POST","","application/json",body.toString().getBytes(StandardCharsets.UTF_8));
                if(created.status!=201)throw new IOException();
                JSONObject request=new JSONObject(new String(created.body,StandardCharsets.UTF_8));
                String id=request.getString("id"),code=request.getString("code"),secret=request.getString("poll_secret");
                // Validate the identifier as a path before displaying it or polling.
                ServerPolicy.target(origin,"/api/v1/pairing/"+id+"/token");
                runOnUiThread(()->{if(active.get()&&credentials.current(generation))status.setText("Code: "+code+"\nRequest: "+id+"\n\nApprove this request in a trusted local admin session. The code expires in five minutes. Keep this dialog open.");});
                long deadline=System.currentTimeMillis()+Math.min(300,request.optInt("expires_in",300))*1000L;
                while(alive&&active.get()&&credentials.current(generation)&&System.currentTimeMillis()<deadline){
                    Thread.sleep(2500);if(!active.get()||!credentials.current(generation))return;
                    byte[] poll=new JSONObject().put("poll_secret",secret).toString().getBytes(StandardCharsets.UTF_8);
                    Transport.Result result=Transport.request(origin,lan,"/api/v1/pairing/"+id+"/token","POST","","application/json",poll);
                    if(result.status==409)continue;
                    if(result.status!=200)throw new IOException();
                    JSONObject approved=new JSONObject(new String(result.body,StandardCharsets.UTF_8));
                    if(!active.get())return;
                    if(!credentials.commit(generation, () -> vault.put(origin,approved.getString("token"))))return;
                    runOnUiThread(()->{if(active.get()&&alive&&credentials.current(generation)){dialog.dismiss();showWorkspace();}});return;
                }
                throw new IOException();
            }catch(Exception e){runOnUiThread(()->{if(active.get()&&alive&&credentials.current(generation)){dialog.dismiss();message("Pairing expired or failed. Check server access, approve a fresh request and try again. No token was saved.");}});}
        });
    }
    private void showWorkspace(){
        destroyWeb();
        final String origin=settings.getString("origin","");final boolean lan=settings.getBoolean("lan",false);final String token;
        try {ServerPolicy.origin(origin,lan);token=vault.get(origin);if(token.isEmpty())throw new IOException();}
        catch(Exception e){vault.clear();showSettings();return;}
        LinearLayout layout=new LinearLayout(this);layout.setOrientation(LinearLayout.VERTICAL);
        LinearLayout toolbar=new LinearLayout(this);
        Button configure=new Button(this);configure.setText("Server / pairing");configure.setOnClickListener(v->showSettings());toolbar.addView(configure);
        Button forget=new Button(this);forget.setText("Forget token");forget.setOnClickListener(v->forgetToken());toolbar.addView(forget);
        layout.addView(toolbar);
        sharedButton=new Button(this);sharedButton.setText("Import shared file (8 MiB max)");sharedButton.setVisibility(sharedFile==null?View.GONE:View.VISIBLE);sharedButton.setOnClickListener(v->confirmShared());layout.addView(sharedButton);
        web=new WebView(this);WebView owner=web;
        WebSettings config=web.getSettings();config.setJavaScriptEnabled(true);config.setDomStorageEnabled(true);
        config.setAllowFileAccess(false);config.setAllowContentAccess(false);config.setBlockNetworkLoads(true);
        config.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);config.setJavaScriptCanOpenWindowsAutomatically(false);config.setSupportMultipleWindows(false);
        CookieManager.getInstance().setAcceptCookie(false);CookieManager.getInstance().setAcceptThirdPartyCookies(web,false);
        web.setWebViewClient(new WebViewClient(){
            @Override public void onPageStarted(WebView view,String url,android.graphics.Bitmap icon){
                if(web==owner&&alive)pageSession=requests.newSession();
            }
            @Override public boolean shouldOverrideUrlLoading(WebView view,WebResourceRequest request){return true;}
            @Override public WebResourceResponse shouldInterceptRequest(WebView view,WebResourceRequest request){
                Uri uri=request.getUrl();
                if(!"https".equals(uri.getScheme())||!"appassets.androidplatform.net".equals(uri.getHost())||uri.getPort()!=-1||uri.getQuery()!=null)
                    return blocked();
                String path=uri.getPath();if(path==null||path.contains("..")||path.contains("\\")||!"GET".equals(request.getMethod()))return blocked();
                if("/".equals(path))path="/index.html";
                try {
                    String asset="web"+path;
                    byte[] bytes;
                    try(InputStream in=getAssets().open(asset)){bytes=readBounded(in,4*1024*1024);}
                    if("/index.html".equals(path)){
                        String html=new String(bytes,StandardCharsets.UTF_8);
                        String bridge;
                        try(InputStream in=getAssets().open("bridge.js")){bridge=new String(readBounded(in,65536),StandardCharsets.UTF_8);}
                        html=html.replace("<head>","<head><script>"+bridge+"</script>");
                        bytes=html.getBytes(StandardCharsets.UTF_8);
                    }
                    String mime=path.endsWith(".html")?"text/html":path.endsWith(".js")?"application/javascript":path.endsWith(".css")?"text/css":path.endsWith(".svg")?"image/svg+xml":path.endsWith(".json")||path.endsWith(".webmanifest")?"application/json":"application/octet-stream";
                    java.util.Map<String,String> headers=new java.util.HashMap<>();
                    headers.put("Content-Security-Policy","default-src 'none'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self'; connect-src 'none'; object-src 'none'; frame-src 'none'; base-uri 'none'; form-action 'none'");
                    headers.put("Cache-Control","no-store");
                    return new WebResourceResponse(mime,"UTF-8",200,"OK",headers,new ByteArrayInputStream(bytes));
                }catch(Exception e){return blocked();}
            }
            @Override public void onReceivedSslError(WebView view,SslErrorHandler handler,android.net.http.SslError error){handler.cancel();}
        });
        web.setWebChromeClient(new WebChromeClient(){
            @Override public boolean onShowFileChooser(WebView view,ValueCallback<Uri[]> callback,FileChooserParams params){
                if(fileCallback!=null)fileCallback.onReceiveValue(null);fileCallback=callback;
                Intent pick=new Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType("*/*");
                try{startActivityForResult(pick,FILE_REQUEST);}catch(Exception e){fileCallback.onReceiveValue(null);fileCallback=null;message("No Android document picker is installed.");}return true;
            }
        });
        web.addJavascriptInterface(new Object(){
            @JavascriptInterface public String session(){return web==owner&&alive?pageSession:"";}
            @JavascriptInterface public void cancel(String identity,int id){
                if(web==owner&&alive)requests.cancel(identity,id);
            }
            @JavascriptInterface public void request(String payload){
                if(web!=owner||!alive)return;
                if(payload.length()>12*1024*1024)return;
                try {
                    JSONObject message=new JSONObject(payload);int id=message.getInt("id");
                    String identity=message.getString("session");
                    if(!requests.current(identity))return;
                    String path=message.getString("path"),method=message.getString("method"),type=message.optString("contentType");
                    ServerPolicy.target(origin,path);
                    byte[] body=Base64.decode(message.optString("body"),Base64.DEFAULT);
                    if(body.length>MAX_IMPORT+65536)throw new IOException();
                    requests.submit(identity,id,Transport.DEADLINE_MS,
                        call -> Transport.request(origin,lan,path,method,token,type,body,call),
                        (r,error) -> reply(owner,identity,id,r==null?0:r.status,
                            r==null?"":Base64.encodeToString(r.body,Base64.NO_WRAP),r==null?"":r.contentType,error==null?"":error));
                }catch(Exception e){/* Malformed untrusted calls cannot access other origins or credentials. */}
            }
            @JavascriptInterface public void disconnect(String identity){runOnUiThread(()->{if(web==owner&&requests.current(identity)){forgetToken();}});}
        },"Ad5xNative");
        layout.addView(web,new LinearLayout.LayoutParams(-1,0,1));setContentView(layout);web.loadUrl(LOCAL+"/index.html");
    }
    private void forgetToken(){
        try{credentials.invalidate(() -> vault.clear());}catch(Exception ignored){}
        showSettings();
    }
    private WebResourceResponse blocked(){return new WebResourceResponse("text/plain","UTF-8",403,"Blocked",Collections.emptyMap(),new ByteArrayInputStream(new byte[0]));}
    private void reply(WebView owner,String identity,int id,int status,String body,String type,String error){
        runOnUiThread(()->{if(alive&&web==owner&&requests.current(identity))owner.evaluateJavascript("window.__ad5xResult("+id+","+status+","+JSONObject.quote(body)+","+JSONObject.quote(type)+","+JSONObject.quote(error)+","+JSONObject.quote(identity)+")",null);});
    }
    private static byte[] readBounded(InputStream input,int max) throws IOException{
        ByteArrayOutputStream output=new ByteArrayOutputStream();byte[] buffer=new byte[8192];int count;
        while((count=input.read(buffer))!=-1){if(output.size()+count>max)throw new IOException("File too large");output.write(buffer,0,count);}return output.toByteArray();
    }
    @Override protected void onActivityResult(int request,int result,Intent intent){
        super.onActivityResult(request,result,intent);
        if(request==FILE_REQUEST&&fileCallback!=null){Uri uri=result==RESULT_OK&&intent!=null?intent.getData():null;fileCallback.onReceiveValue(uri!=null&&"content".equals(uri.getScheme())?new Uri[]{uri}:null);fileCallback=null;}
    }
    private void confirmShared(){
        if(sharedFile==null||web==null)return;
        new AlertDialog.Builder(this).setMessage("Import this shared STL, 3MF or G-code into your server library? No print is started. Files are limited to 8 MiB.")
            .setNegativeButton("Cancel",null).setPositiveButton("Import",(d,w)->{
                Uri uri=sharedFile;WebView owner=web;
                io.execute(()->{
                    try{
                        String filename="shared-model.stl";
                        try(Cursor c=getContentResolver().query(uri,new String[]{OpenableColumns.DISPLAY_NAME},null,null,null)){if(c!=null&&c.moveToFirst())filename=c.getString(0);}
                        if(filename==null||!filename.matches("[^/\\\\\\r\\n]+\\.(?i:stl|3mf|gcode)"))throw new IOException();
                        byte[] bytes;try(InputStream in=getContentResolver().openInputStream(uri)){if(in==null)throw new IOException();bytes=readBounded(in,MAX_IMPORT);}
                        String encoded=Base64.encodeToString(bytes,Base64.NO_WRAP),name=filename;
                        runOnUiThread(()->{if(web!=owner||!alive)return;
                            owner.evaluateJavascript("(()=>{const input=document.querySelector('input[type=file]');if(!input||input.disabled)return false;const bytes=Uint8Array.from(atob("+JSONObject.quote(encoded)+"),c=>c.charCodeAt(0));const dt=new DataTransfer();dt.items.add(new File([bytes],"+JSONObject.quote(name)+"));input.files=dt.files;input.dispatchEvent(new Event('change',{bubbles:true}));return true;})()",value->{if("true".equals(value)){sharedFile=null;sharedButton.setVisibility(View.GONE);}else message("Open Print or Library, wait for the connection, then retry import.");});
                        });
                    }catch(Exception e){runOnUiThread(()->message("Shared file unavailable, unsupported or larger than 8 MiB. Choose STL, 3MF or G-code with the file picker instead."));}
                });
            }).show();
    }
    @Override protected void onDestroy(){credentials.begin();alive=false;if(pairing!=null)pairing.set(false);destroyWeb();requests.close();io.shutdownNow();super.onDestroy();}
}
