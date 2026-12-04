package link.ad5x;

import android.app.Activity;
import android.app.Instrumentation;
import android.content.Intent;
import android.os.Bundle;
import android.view.View;
import android.view.ViewGroup;
import android.webkit.WebView;
import android.widget.Button;
import android.widget.EditText;
import java.lang.reflect.Field;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;

/** Real-device smoke, intentionally separate from desktop JDK/Node tests.
 * Requires a disposable mock API origin supplied by -e origin; never a printer.
 * Fresh app data is required. Test pairing must be approved by the fixture server.
 */
public final class SmokeInstrumentation extends Instrumentation {
    private Bundle args;
    @Override public void onCreate(Bundle args) { this.args=args; start(); }
    interface Check { boolean ok() throws Exception; }
    private void await(Check check, String message) throws Exception {
        long end=System.currentTimeMillis()+90000;
        while(System.currentTimeMillis()<end){if(check.ok())return;Thread.sleep(500);}
        throw new AssertionError(message);
    }
    private View find(View root, Class<?> type, String text) {
        if(type.isInstance(root) && (!(root instanceof android.widget.TextView) || text==null || ((android.widget.TextView)root).getText().toString().contains(text)))return root;
        if(root instanceof ViewGroup)for(int i=0;i<((ViewGroup)root).getChildCount();i++){View found=find(((ViewGroup)root).getChildAt(i),type,text);if(found!=null)return found;}
        return null;
    }
    private String eval(WebView web,String script) throws Exception {
        CountDownLatch ready=new CountDownLatch(1);String[] value={null};
        runOnMainSync(()->web.evaluateJavascript(script,v->{value[0]=v;ready.countDown();}));
        if(!ready.await(20,TimeUnit.SECONDS))throw new AssertionError("WebView evaluation timeout");
        return value[0];
    }
    @Override public void onStart() {
        Bundle result=new Bundle(); Activity activity=null;
        try {
            String origin=args.getString("origin");
            if(origin==null || !origin.startsWith("http://10.0.2.2:"))throw new AssertionError("Use disposable host mock API at http://10.0.2.2:PORT");
            Intent intent=new Intent().setClassName("link.ad5x.android","link.ad5x.MainActivity").addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            activity=startActivitySync(intent);final Activity owner=activity;
            runOnMainSync(()->{
                View root=owner.getWindow().getDecorView();
                EditText input=(EditText)find(root,EditText.class,null);if(input==null)throw new AssertionError("Fresh pairing form missing");
                input.setText(origin);
                ((android.widget.CheckBox)find(root,android.widget.CheckBox.class,null)).setChecked(true);
                ((Button)find(root,Button.class,"Pair with server approval")).performClick();
            });
            Field webField=MainActivity.class.getDeclaredField("web");webField.setAccessible(true);
            await(()->webField.get(owner)!=null,"Pairing did not reach workspace");
            WebView web=(WebView)webField.get(owner);
            await(()->"true".equals(eval(web,"document.body.innerText.includes('Library')")),"Bundled UI did not render");
            if(!"\"https://appassets.androidplatform.net\"".equals(eval(web,"location.origin")))throw new AssertionError("Unexpected workspace origin");
            if(!"true".equals(eval(web,"!!window.Ad5xNative && typeof fetch==='function'")))throw new AssertionError("Native bridge absent");
            eval(web,"window.__smoke=null;fetch('/api/v1/printers/ad5x/status').then(r=>r.json()).then(x=>window.__smoke=x.mode).catch(()=>window.__smoke='error');true");
            await(()->"\"mock\"".equals(eval(web,"window.__smoke")),"Authenticated native read failed");
            // Exercise actual WebView File/FormData -> JS bridge -> native upload, not a desktop surrogate.
            eval(web,"window.__import=null;const data=new FormData();data.append('file',new File(['solid smoke\\nendsolid smoke\\n'],'android-smoke.stl'));fetch('/api/v1/projects',{method:'POST',body:data}).then(async r=>{const x=await r.json();window.__import=r.status===201 && typeof x.id==='string'?'ok':'bad'}).catch(()=>window.__import='error');true");
            await(()->"\"ok\"".equals(eval(web,"window.__import")),"WebView multipart import failed");
            result.putString("stream","PASS: native launch, pairing, bundled WebView origin, authenticated mock status, multipart library import. No physical actions.\n");
            finish(Activity.RESULT_OK,result);
        } catch(Throwable error) {
            result.putString("stream","FAIL: "+error.getClass().getSimpleName()+": "+error.getMessage()+"\n");
            finish(Activity.RESULT_CANCELED,result);
        }
    }
}
