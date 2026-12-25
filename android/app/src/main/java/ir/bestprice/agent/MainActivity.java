package ir.bestprice.agent;

import android.app.Activity;
import android.os.Bundle;
import android.view.Gravity;
import android.view.View;
import android.webkit.JavascriptInterface;
import android.webkit.WebChromeClient;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;
import android.widget.TextView;

import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;

public class MainActivity extends Activity {
    private FrameLayout root;
    private TextView status;
    private WebView webView;
    private volatile boolean starting = false;

    @Override protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        getWindow().setStatusBarColor(0xFFF8FAFC);
        getWindow().setNavigationBarColor(0xFFF8FAFC);
        getWindow().getDecorView().setSystemUiVisibility(
                View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR | View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR);
        root = new FrameLayout(this);
        status = new TextView(this);
        status.setText("در حال آماده‌سازی برنامه...");
        status.setTextSize(17);
        status.setTextColor(0xFF1E293B);
        status.setGravity(Gravity.CENTER);
        status.setPadding(28, 28, 28, 28);
        root.addView(status, new FrameLayout.LayoutParams(-1, -1));
        setContentView(root);
        startBackend();
    }

    private void startBackend() {
        if (starting) return;
        starting = true;
        status.setText("در حال آماده‌سازی موتور داخلی...");
        new Thread(() -> {
            try {
                copyBackendAssets();
                if (!Python.isStarted()) Python.start(new AndroidPlatform(getApplicationContext()));
                Python.getInstance().getModule("bootstrap")
                        .callAttr("initialize", getFilesDir().getAbsolutePath());
                runOnUiThread(this::showWebApp);
            } catch (Exception e) {
                runOnUiThread(() -> {
                    status.setText("راه‌اندازی برنامه ناموفق بود:\n" + e.getMessage()
                            + "\n\nبرای تلاش دوباره لمس کنید.");
                    status.setOnClickListener(v -> { status.setOnClickListener(null); startBackend(); });
                });
            } finally { starting = false; }
        }, "bestprice-init").start();
    }

    private void copyBackendAssets() throws IOException {
        String[] names = getAssets().list("appdata");
        if (names == null) throw new IOException("فایل‌های موتور برنامه پیدا نشد.");
        File destination = getFilesDir();
        for (String name : names) {
            File out = new File(destination, name);
            try (InputStream in = getAssets().open("appdata/" + name);
                 FileOutputStream stream = new FileOutputStream(out)) {
                byte[] buffer = new byte[16384];
                int count;
                while ((count = in.read(buffer)) != -1) stream.write(buffer, 0, count);
            }
        }
    }

    private final class NativeBridge {
        @JavascriptInterface
        public String request(String path, String method, String body) {
            return Python.getInstance().getModule("bootstrap")
                    .callAttr("request", path, method, body).toString();
        }
    }

    private void showWebApp() {
        if (isFinishing()) return;
        webView = new WebView(this);
        WebSettings settings = webView.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setAllowFileAccess(true);
        settings.setAllowContentAccess(false);
        webView.addJavascriptInterface(new NativeBridge(), "NativeApi");
        webView.setWebViewClient(new WebViewClient());
        webView.setWebChromeClient(new WebChromeClient());
        root.removeAllViews();
        root.addView(webView, new FrameLayout.LayoutParams(-1, -1));
        webView.loadUrl("file:///android_asset/appdata/index.html");
    }

    @Override public void onBackPressed() {
        if (webView != null && webView.canGoBack()) webView.goBack();
        else super.onBackPressed();
    }

    @Override protected void onDestroy() {
        if (webView != null) {
            webView.removeJavascriptInterface("NativeApi");
            webView.destroy();
        }
        super.onDestroy();
    }
}