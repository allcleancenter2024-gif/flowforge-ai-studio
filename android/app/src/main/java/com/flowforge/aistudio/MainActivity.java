package com.flowforge.aistudio;

import android.annotation.SuppressLint;
import android.app.Activity;
import android.app.AlertDialog;
import android.app.DownloadManager;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.net.Uri;
import android.os.Bundle;
import android.os.Environment;
import android.text.InputType;
import android.util.TypedValue;
import android.view.Gravity;
import android.webkit.DownloadListener;
import android.webkit.JavascriptInterface;
import android.webkit.URLUtil;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;

public class MainActivity extends Activity {

    private static final String PREFS_NAME = "flowforge_prefs";
    private static final String KEY_SERVER_URL = "server_url";
    private static final String DEFAULT_SERVER_URL = "http://192.168.45.148:3100";
    private static final int FILE_CHOOSER_REQUEST_CODE = 1001;

    private WebView webView;
    private TextView urlStatusText;
    private ValueCallback<Uri[]> filePathCallback;

    @SuppressLint("SetJavaScriptEnabled")
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(Color.parseColor("#0B1120"));

        // Compact native top bar for server switching & quick navigation
        LinearLayout toolbar = new LinearLayout(this);
        toolbar.setOrientation(LinearLayout.HORIZONTAL);
        toolbar.setGravity(Gravity.CENTER_VERTICAL);
        toolbar.setBackgroundColor(Color.parseColor("#1E293B"));
        int padH = dp(8);
        int padV = dp(6);
        toolbar.setPadding(padH, padV, padH, padV);

        urlStatusText = new TextView(this);
        urlStatusText.setTextColor(Color.parseColor("#38BDF8"));
        urlStatusText.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12);
        urlStatusText.setSingleLine(true);
        LinearLayout.LayoutParams urlParams = new LinearLayout.LayoutParams(
                0, LinearLayout.LayoutParams.WRAP_CONTENT, 1.0f);
        toolbar.addView(urlStatusText, urlParams);

        toolbar.addView(makeNavButton("제어판", () -> loadPath("/")));
        toolbar.addView(makeNavButton("QC", () -> loadPath("/qc.html")));
        toolbar.addView(makeNavButton("검수", () -> loadPath("/review.html")));
        toolbar.addView(makeNavButton("가이드", () -> loadPath("/guide.html")));
        toolbar.addView(makeNavButton("서버", this::showServerUrlDialog));

        webView = new WebView(this);
        webView.setBackgroundColor(Color.parseColor("#0B1120"));
        WebSettings settings = webView.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setDatabaseEnabled(true);
        settings.setAllowFileAccess(true);
        settings.setMediaPlaybackRequiresUserGesture(false);
        settings.setUseWideViewPort(true);
        settings.setLoadWithOverviewMode(true);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_ALWAYS_ALLOW);

        webView.addJavascriptInterface(new Object() {
            @JavascriptInterface
            public void openServerSettings() {
                runOnUiThread(() -> showServerUrlDialog());
            }

            @JavascriptInterface
            public void retryLoad() {
                runOnUiThread(() -> loadPath("/"));
            }
        }, "FlowForgeAndroid");

        webView.setWebViewClient(new WebViewClient() {
            @Override
            public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
                if (request != null && request.isForMainFrame()) {
                    showOfflineHelpPage(getServerUrl(), String.valueOf(error.getDescription()));
                }
            }
        });

        webView.setWebChromeClient(new WebChromeClient() {
            @Override
            public boolean onShowFileChooser(
                    WebView webView,
                    ValueCallback<Uri[]> filePathCallback,
                    FileChooserParams fileChooserParams
            ) {
                if (MainActivity.this.filePathCallback != null) {
                    MainActivity.this.filePathCallback.onReceiveValue(null);
                }
                MainActivity.this.filePathCallback = filePathCallback;
                Intent intent = new Intent(Intent.ACTION_GET_CONTENT);
                intent.addCategory(Intent.CATEGORY_OPENABLE);
                intent.setType("*/*");
                try {
                    startActivityForResult(Intent.createChooser(intent, "파일 선택"), FILE_CHOOSER_REQUEST_CODE);
                } catch (Exception e) {
                    MainActivity.this.filePathCallback = null;
                    Toast.makeText(MainActivity.this, "파일 선택기를 열 수 없습니다.", Toast.LENGTH_SHORT).show();
                    return false;
                }
                return true;
            }
        });

        webView.setDownloadListener(new DownloadListener() {
            @Override
            public void onDownloadStart(String url, String userAgent, String contentDisposition, String mimeType, long contentLength) {
                try {
                    DownloadManager.Request req = new DownloadManager.Request(Uri.parse(url));
                    req.setMimeType(mimeType);
                    req.addRequestHeader("User-Agent", userAgent);
                    String filename = URLUtil.guessFileName(url, contentDisposition, mimeType);
                    req.setTitle(filename);
                    req.setDescription("FlowForge AI Studio 다운로드");
                    req.setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED);
                    req.setDestinationInExternalPublicDir(Environment.DIRECTORY_DOWNLOADS, filename);
                    DownloadManager dm = (DownloadManager) getSystemService(DOWNLOAD_SERVICE);
                    if (dm != null) {
                        dm.enqueue(req);
                        Toast.makeText(MainActivity.this, "다운로드 시작: " + filename, Toast.LENGTH_SHORT).show();
                    }
                } catch (Exception e) {
                    Toast.makeText(MainActivity.this, "다운로드 오류: " + e.getMessage(), Toast.LENGTH_SHORT).show();
                }
            }
        });

        root.addView(toolbar, new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT));
        root.addView(webView, new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, 0, 1.0f));
        setContentView(root);

        SharedPreferences prefs = getSharedPreferences(PREFS_NAME, MODE_PRIVATE);
        if (!prefs.contains(KEY_SERVER_URL)) {
            updateToolbarLabel();
            showServerUrlDialog();
        } else {
            loadPath("/");
        }
    }

    private Button makeNavButton(String title, Runnable action) {
        Button btn = new Button(this);
        btn.setText(title);
        btn.setAllCaps(false);
        btn.setTextSize(TypedValue.COMPLEX_UNIT_SP, 11);
        btn.setTextColor(Color.WHITE);
        btn.setBackgroundColor(Color.parseColor("#334155"));
        int p = dp(6);
        btn.setPadding(p, dp(4), p, dp(4));
        btn.setMinWidth(0);
        btn.setMinimumWidth(0);
        btn.setMinHeight(0);
        btn.setMinimumHeight(dp(30));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        lp.setMargins(dp(4), 0, 0, 0);
        btn.setLayoutParams(lp);
        btn.setOnClickListener(v -> action.run());
        return btn;
    }

    private int dp(int value) {
        return Math.round(TypedValue.applyDimension(
                TypedValue.COMPLEX_UNIT_DIP, value, getResources().getDisplayMetrics()));
    }

    private String getServerUrl() {
        SharedPreferences prefs = getSharedPreferences(PREFS_NAME, MODE_PRIVATE);
        String url = prefs.getString(KEY_SERVER_URL, DEFAULT_SERVER_URL).trim();
        while (url.endsWith("/")) {
            url = url.substring(0, url.length() - 1);
        }
        return url;
    }

    private void saveServerUrl(String rawUrl) {
        String clean = rawUrl == null ? "" : rawUrl.trim();
        if (!clean.startsWith("http://") && !clean.startsWith("https://")) {
            clean = "http://" + clean;
        }
        while (clean.endsWith("/")) {
            clean = clean.substring(0, clean.length() - 1);
        }
        getSharedPreferences(PREFS_NAME, MODE_PRIVATE)
                .edit()
                .putString(KEY_SERVER_URL, clean)
                .apply();
    }

    private void updateToolbarLabel() {
        String url = getServerUrl().replace("http://", "").replace("https://", "");
        urlStatusText.setText("FlowForge · " + url);
    }

    private void loadPath(String path) {
        updateToolbarLabel();
        webView.loadUrl(getServerUrl() + path);
    }

    private void showServerUrlDialog() {
        EditText input = new EditText(this);
        input.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        input.setText(getServerUrl());
        input.setHint("http://192.168.x.x:3100 또는 https://pc.ts.net");
        int pad = dp(16);
        input.setPadding(pad, pad, pad, pad);

        new AlertDialog.Builder(this)
                .setTitle("FlowForge PC 서버 주소 설정")
                .setMessage("Windows PC의 같은 Wi-Fi IP(:3100 또는 :8200) 또는 Tailscale 주소를 입력하세요.")
                .setView(input)
                .setPositiveButton("연결", (dialog, which) -> {
                    saveServerUrl(input.getText().toString());
                    loadPath("/");
                })
                .setNegativeButton("취소", (dialog, which) -> {
                    if (webView.getUrl() == null) {
                        loadPath("/");
                    }
                })
                .show();
    }

    private void showOfflineHelpPage(String serverUrl, String reason) {
        String safeUrl = serverUrl.replace("<", "&lt;").replace(">", "&gt;");
        String safeReason = reason == null ? "" : reason.replace("<", "&lt;").replace(">", "&gt;");
        String html = "<!DOCTYPE html><html lang='ko'><head><meta charset='UTF-8'>"
                + "<meta name='viewport' content='width=device-width,initial-scale=1.0'>"
                + "<style>body{background:#0b1120;color:#f8fafc;font-family:sans-serif;padding:24px;line-height:1.6}"
                + ".card{background:#1e293b;border:1px solid #334155;border-radius:14px;padding:20px}"
                + "h2{color:#38bdf8;margin-top:0}code{background:#0f172a;padding:2px 6px;border-radius:6px}"
                + "button{background:#0284c7;color:#fff;border:none;border-radius:8px;padding:10px 16px;font-weight:700;margin-right:8px;margin-top:12px}"
                + ".sec{background:#334155}</style></head><body><div class='card'>"
                + "<h2>PC 서버에 연결할 수 없습니다</h2>"
                + "<p>대상 주소: <code>" + safeUrl + "</code></p>"
                + "<p style='color:#94a3b8;font-size:13px'>원인: " + safeReason + "</p>"
                + "<ol style='font-size:14px;color:#cbd5e1'>"
                + "<li>Windows PC에서 Docker Compose(3100) 또는 단독 EXE(8200)가 실행 중인지 확인하세요.</li>"
                + "<li>PC와 스마트폰이 같은 Wi-Fi 또는 Tailscale VPN에 연결되어 있는지 확인하세요.</li>"
                + "<li>Windows 방화벽에서 3100 또는 8200 포트가 허용되어 있는지 확인하세요.</li>"
                + "</ol>"
                + "<button onclick='FlowForgeAndroid.openServerSettings()'>서버 주소 변경</button>"
                + "<button class='sec' onclick='FlowForgeAndroid.retryLoad()'>다시 연결</button>"
                + "</div></body></html>";
        webView.loadDataWithBaseURL(null, html, "text/html", "UTF-8", null);
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode == FILE_CHOOSER_REQUEST_CODE && filePathCallback != null) {
            Uri[] results = null;
            if (resultCode == RESULT_OK && data != null) {
                String dataString = data.getDataString();
                if (dataString != null) {
                    results = new Uri[]{Uri.parse(dataString)};
                }
            }
            filePathCallback.onReceiveValue(results);
            filePathCallback = null;
        }
    }

    @Override
    public void onBackPressed() {
        if (webView != null && webView.canGoBack()) {
            webView.goBack();
        } else {
            super.onBackPressed();
        }
    }
}
