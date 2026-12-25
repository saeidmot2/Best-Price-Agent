package ir.bestprice.agent;

import android.app.Activity;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.Gravity;
import android.view.View;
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
import java.net.HttpURLConnection;
import java.net.URL;

public class MainActivity extends Activity {
    private static final String HOME = "http://127.0.0.1:8001/";
    private final Handler handler = new Handler(Looper.getMainLooper());
    private FrameLayout root;
    private TextView status;
    private WebView webView;
    private volatile boolean starting = false;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        getWindow().setStatusBarColor(0xFFF8FAFC);
        getWindow().setNavigationBarColor(0xFFF8FAFC);
        getWindow().getDecorView().setSystemUiVisibility(
                View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR | View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR);
        root = new FrameLayout(this);
        status = new TextView(this);
        status.setText("در حال آماده‌سازی موتور جستجو...");
        status.setTextSize(17);
        status.setTextColor(0xFF1E293B);
        status.setGravity(Gravity.CENTER);
        status.setPadding(28, 28, 28, 28);
        root.addView(status, new FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT));
        setContentView(root);
        startBackend();
    }

    private void startBackend() {
        if (starting) return;
        starting = true;
        status.setText("در حال راه‌اندازی موتور برنامه...");
        new Thread(() -> {
            try {
                copyBackendAssets();
                if (!Python.isStarted()) {
                    Python.start(new AndroidPlatform(getApplicationContext()));
                }
                Python.getInstance().getModule("bootstrap")
                        .callAttr("start", getFilesDir().getAbsolutePath());
                waitForBackend();
            } catch (Exception e) {
                showError("راه‌اندازی برنامه ناموفق بود:\n" + e.getMessage());
            } finally {
                starting = false;
            }
        }, "bestprice-startup").start();
    }

    private void copyBackendAssets() throws IOException {
        String[] names = getAssets().list("appdata");
        if (names == null) throw new IOException("فایل‌های موتور برنامه پیدا نشد.");
        File destination = getFilesDir();
        for (String name : names) {
            File out = new File(destination, name);
            try (InputStream in = getAssets().open("appdata/" + name);
                 FileOutputStream stream = new FileOutputStream(out)) {
                byte[] buffer = new byte[16 * 1024];
                int count;
                while ((count = in.read(buffer)) != -1) stream.write(buffer, 0, count);
            }
        }
    }

    private void waitForBackend() {
        for (int i = 0; i < 80; i++) {
            HttpURLConnection connection = null;
            try {
                connection = (HttpURLConnection) new URL(HOME + "api/health").openConnection();
                connection.setConnectTimeout(1000);
                connection.setReadTimeout(1000);
                if (connection.getResponseCode() == 200) {
                    handler.post(this::showWebApp);
                    return;
                }
            } catch (Exception ignored) {
            } finally {
                if (connection != null) connection.disconnect();
            }
            try { Thread.sleep(350); } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
                break;
            }
        }
        showError("موتور جستجو در زمان مقرر آماده نشد. برنامه را دوباره باز کنید.");
    }

    private void showWebApp() {
        runOnUiThread(() -> {
            if (isFinishing()) return;
            webView = new WebView(this);
            WebSettings settings = webView.getSettings();
            settings.setJavaScriptEnabled(true);
            settings.setDomStorageEnabled(true);
            settings.setDatabaseEnabled(true);
            settings.setAllowFileAccess(false);
            settings.setAllowContentAccess(false);
            settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
            webView.setWebViewClient(new WebViewClient());
            webView.setWebChromeClient(new WebChromeClient());
            root.removeAllViews();
            root.addView(webView, new FrameLayout.LayoutParams(
                    FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT));
            webView.loadUrl(HOME);
        });
    }

    private void showError(String message) {
        handler.post(() -> {
            status.setText(message + "\n\nبرای تلاش دوباره لمس کنید.");
            status.setOnClickListener(v -> {
                status.setOnClickListener(null);
                startBackend();
            });
        });
    }

    @Override
    public void onBackPressed() {
        if (webView != null && webView.canGoBack()) webView.goBack();
        else super.onBackPressed();
    }

    @Override
    protected void onDestroy() {
        if (webView != null) webView.destroy();
        super.onDestroy();
    }
}
