package app.goldpilot;

import android.app.Activity;
import android.content.Intent;
import android.os.Build;
import android.os.Bundle;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.LinearLayout;
import android.widget.Switch;

public class MainActivity extends Activity {
    private WebView screen;
    private Switch power;

    @Override
    protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        if (Build.VERSION.SDK_INT >= 33) requestPermissions(new String[]{"android.permission.POST_NOTIFICATIONS"}, 1);
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setFitsSystemWindows(true);
        power = new Switch(this);
        power.setText("Tuner");
        power.setTextSize(22);
        power.setPadding(40, 40, 40, 40);
        screen = new WebView(this);
        screen.getSettings().setJavaScriptEnabled(true);
        screen.setWebViewClient(new WebViewClient() {
            @Override
            public void onReceivedError(WebView view, WebResourceRequest req, WebResourceError err) {
                if (req.isForMainFrame()) view.postDelayed(() -> show(), 1000);
            }
        });
        root.addView(power);
        root.addView(screen, new LinearLayout.LayoutParams(-1, 0, 1));
        setContentView(root);
        power.setChecked(TunerService.running);
        power.setOnCheckedChangeListener((button, on) -> {
            Intent service = new Intent(this, TunerService.class);
            TunerService.running = on;
            if (!on) stopService(service);
            else if (Build.VERSION.SDK_INT >= 26) startForegroundService(service);
            else startService(service);
            show();
        });
        show();
    }

    private void show() {
        if (power.isChecked()) screen.loadUrl("http://127.0.0.1:8765/view");
        else screen.loadData("<h2 style='font-family:sans-serif'>Tuner is off</h2>", "text/html", "utf-8");
    }
}
