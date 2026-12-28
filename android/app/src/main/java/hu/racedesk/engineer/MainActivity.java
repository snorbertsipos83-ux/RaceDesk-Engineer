package hu.racedesk.engineer;

import android.Manifest;
import android.app.Activity;
import android.content.pm.PackageManager;
import android.media.MediaRecorder;
import java.io.File;
import java.io.FileInputStream;
import java.io.OutputStream;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.text.InputType;
import android.view.Gravity;
import android.view.KeyEvent;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowManager;
import android.speech.tts.TextToSpeech;
import android.webkit.JavascriptInterface;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;

import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.Inet4Address;
import java.net.InetAddress;
import java.net.NetworkInterface;
import java.net.URL;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Locale;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicReference;

/**
 * RaceDesk Engineer – tévére és telefonra.
 * Megkeresi a helyi hálózaton a gépen futó RaceDesk-Engineer programot (http://IP:8765/ping),
 * majd teljes képernyőn megnyitja a Pit Wall képernyőt.
 */
public class MainActivity extends Activity {
    static final int PORT = 8765;
    static final int TEAL = Color.rgb(24, 214, 200);

    private final Handler ui = new Handler(Looper.getMainLooper());
    private FrameLayout root;
    private WebView web;
    private LinearLayout panel;
    private TextView status;
    private EditText ipField;
    private int connectionGeneration; // Only accessed on the UI thread.
    private String currentHost = null;
    private TextToSpeech tts;
    private volatile boolean ttsReady = false;

    /** A weboldal ezen keresztül olvastatja fel a mérnök rádióüzeneteit (Android szövegfelolvasó). */
    public class TtsBridge {
        @JavascriptInterface
        public void speak(String text, String lang) {
            if (!ttsReady || text == null) return;
            ui.post(() -> {
                Locale loc = (lang != null && lang.startsWith("en")) ? Locale.UK : new Locale("hu", "HU");
                if (tts.isLanguageAvailable(loc) >= TextToSpeech.LANG_AVAILABLE) tts.setLanguage(loc);
                tts.speak(text, TextToSpeech.QUEUE_ADD, null, "rd" + System.nanoTime());
            });
        }

        /** Ugyanaz, mint a speak, de a beállított hangerővel (0–1). */
        @JavascriptInterface
        public void speakVol(String text, String lang, double vol) {
            if (!ttsReady || text == null) return;
            ui.post(() -> {
                Locale loc = (lang != null && lang.startsWith("en")) ? Locale.UK : new Locale("hu", "HU");
                if (tts.isLanguageAvailable(loc) >= TextToSpeech.LANG_AVAILABLE) tts.setLanguage(loc);
                android.os.Bundle p = new android.os.Bundle();
                p.putFloat(TextToSpeech.Engine.KEY_PARAM_VOLUME, (float) Math.max(0.0, Math.min(1.0, vol)));
                tts.speak(text, TextToSpeech.QUEUE_ADD, p, "rd" + System.nanoTime());
            });
        }

        @JavascriptInterface
        public void stop() {
            if (ttsReady) ui.post(() -> tts.stop());
        }
    }

    /** Rádió gombnyomásra: a mikrofont natívan vesszük fel (a weboldal http-n nem férhet hozzá),
     *  majd a gépre küldjük (/mernok/hang), ott ElevenLabs alakítja szöveggé, és a mérnök válaszol. */
    private MediaRecorder rec;
    private File recFile;
    private final ExecutorService upl = Executors.newSingleThreadExecutor();

    public class RadioBridge {
        @JavascriptInterface
        public boolean available() {
            return getPackageManager().hasSystemFeature(PackageManager.FEATURE_MICROPHONE);
        }

        @JavascriptInterface
        public void start() {
            ui.post(() -> {
                if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
                    requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO}, 42);
                    js("window.pttKesz&&pttKesz({ok:false,err:'mic-engedely'})");
                    return;
                }
                try {
                    if (rec != null) { try { rec.release(); } catch (Exception ignored) {} }
                    recFile = new File(getCacheDir(), "radio.m4a");
                    rec = new MediaRecorder();
                    rec.setAudioSource(MediaRecorder.AudioSource.MIC);
                    rec.setOutputFormat(MediaRecorder.OutputFormat.MPEG_4);
                    rec.setAudioEncoder(MediaRecorder.AudioEncoder.AAC);
                    rec.setAudioSamplingRate(16000);
                    rec.setAudioEncodingBitRate(48000);
                    rec.setOutputFile(recFile.getAbsolutePath());
                    rec.prepare();
                    rec.start();
                } catch (Exception e) {
                    rec = null;
                    js("window.pttKesz&&pttKesz({ok:false,err:'mikrofon'})");
                }
            });
        }

        @JavascriptInterface
        public void stop(String lang) {
            ui.post(() -> {
                if (rec == null) return;
                boolean ok = true;
                try { rec.stop(); } catch (Exception e) { ok = false; }
                try { rec.release(); } catch (Exception ignored) {}
                rec = null;
                if (!ok || recFile == null || currentHost == null) { js("window.pttKesz&&pttKesz({ok:false,err:'rovid'})"); return; }
                final File f = recFile; final String host = currentHost; final String l = "en".equals(lang) ? "en" : "hu";
                upl.execute(() -> {
                    String valasz = "{\"ok\":false,\"err\":\"halozat\"}";
                    try {
                        HttpURLConnection c = (HttpURLConnection) new URL("http://" + host + ":" + PORT + "/mernok/hang?l=" + l).openConnection();
                        c.setRequestMethod("POST"); c.setDoOutput(true); c.setConnectTimeout(4000); c.setReadTimeout(45000);
                        c.setRequestProperty("Content-Type", "audio/mp4");
                        c.setFixedLengthStreamingMode((int) f.length());
                        try (OutputStream o = c.getOutputStream(); FileInputStream in = new FileInputStream(f)) {
                            byte[] buf = new byte[8192]; int n; while ((n = in.read(buf)) > 0) o.write(buf, 0, n);
                        }
                        try (InputStream in = c.getInputStream()) {
                            java.io.ByteArrayOutputStream bo = new java.io.ByteArrayOutputStream(); byte[] buf = new byte[4096]; int n;
                            while ((n = in.read(buf)) > 0) bo.write(buf, 0, n);
                            valasz = bo.toString("UTF-8");
                        }
                    } catch (Exception ignored) {}
                    final String v = valasz;
                    ui.post(() -> js("window.pttKesz&&pttKesz(" + v + ")"));
                });
            });
        }
    }

    private void js(String code) { if (web != null) web.evaluateJavascript(code, null); }

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        root = new FrameLayout(this);
        root.setBackgroundColor(Color.rgb(6, 8, 11));

        web = new WebView(this);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setMediaPlaybackRequiresUserGesture(false);   // az ElevenLabs hang érintés nélkül is szóljon
        s.setCacheMode(WebSettings.LOAD_NO_CACHE);
        web.setBackgroundColor(Color.rgb(6, 8, 11));
        web.setFocusable(true);
        web.setFocusableInTouchMode(true);
        web.setWebViewClient(new WebViewClient() {
            @Override
            public void onReceivedError(WebView v, WebResourceRequest req, WebResourceError err) {
                if (req.isForMainFrame()) {
                    final int request = connectionGeneration;
                    ui.postDelayed(() -> {
                        if (request == connectionGeneration) showSearch("A kapcsolat megszakadt a géppel. Újrakeresés…", true);
                    }, 1500);
                }
            }
        });
        tts = new TextToSpeech(this, st -> ttsReady = (st == TextToSpeech.SUCCESS));
        web.addJavascriptInterface(new TtsBridge(), "RaceDeskTTS");
        web.addJavascriptInterface(new RadioBridge(), "RaceDeskRadio");
        web.setVisibility(View.GONE);
        root.addView(web, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));

        panel = buildPanel();
        root.addView(panel, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        setContentView(root);
        hideSystemUi();
        showSearch("A gép keresése a hálózaton…", true);
    }

    private LinearLayout buildPanel() {
        LinearLayout p = new LinearLayout(this);
        p.setOrientation(LinearLayout.VERTICAL);
        p.setGravity(Gravity.CENTER);
        p.setPadding(48, 48, 48, 48);

        TextView title = new TextView(this);
        title.setText("RACEDESK ENGINEER");
        title.setTextColor(TEAL);
        title.setTextSize(40);
        title.setLetterSpacing(0.15f);
        title.setGravity(Gravity.CENTER);
        p.addView(title);

        status = new TextView(this);
        status.setTextColor(Color.rgb(217, 225, 234));
        status.setTextSize(20);
        status.setGravity(Gravity.CENTER);
        status.setPadding(0, 24, 0, 24);
        p.addView(status);

        TextView hint = new TextView(this);
        hint.setText("Indítsd el a gépen a RaceDesk-Engineer programot. Ugyanazon a Wi-Fin / hálózaton kell lennie.\nHa nem találja, írd be a gép IP-címét (a RaceDesk-Engineer ablakában látod):");
        hint.setTextColor(Color.rgb(123, 135, 148));
        hint.setTextSize(15);
        hint.setGravity(Gravity.CENTER);
        p.addView(hint);

        LinearLayout row = new LinearLayout(this);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setGravity(Gravity.CENTER);
        row.setPadding(0, 20, 0, 0);
        ipField = new EditText(this);
        ipField.setHint("pl. 192.168.1.20");
        ipField.setTextColor(Color.WHITE);
        ipField.setHintTextColor(Color.rgb(74, 85, 98));
        ipField.setInputType(InputType.TYPE_CLASS_TEXT);
        ipField.setSingleLine(true);
        ipField.setMinWidth(420);
        row.addView(ipField);
        Button go = new Button(this);
        go.setText("Kapcsolódás");
        go.setOnClickListener(v -> {
            String ip = ipField.getText().toString().trim();
            if (!ip.isEmpty()) tryManual(ip);
        });
        row.addView(go);
        Button again = new Button(this);
        again.setText("Keresés újra");
        again.setOnClickListener(v -> showSearch("A gép keresése a hálózaton…", true));
        row.addView(again);
        p.addView(row);
        return p;
    }

    private void hideSystemUi() {
        root.setSystemUiVisibility(View.SYSTEM_UI_FLAG_FULLSCREEN | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION
                | View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY | View.SYSTEM_UI_FLAG_LAYOUT_STABLE
                | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION);
    }

    private SharedPreferences prefs() {
        return getSharedPreferences("racedesk", MODE_PRIVATE);
    }

    private void showSearch(String msg, boolean start) {
        web.setVisibility(View.GONE);
        web.loadUrl("about:blank");
        currentHost = null;
        panel.setVisibility(View.VISIBLE);
        status.setText(msg);
        String last = prefs().getString("host", "");
        if (ipField.getText().length() == 0 && !last.isEmpty()) ipField.setText(last);
        if (start) startSearch();
    }

    private void open(String host) {
        connectionGeneration++;
        currentHost = host;
        prefs().edit().putString("host", host).apply();
        panel.setVisibility(View.GONE);
        web.setVisibility(View.VISIBLE);
        web.loadUrl("http://" + host + ":" + PORT + "/");
        web.requestFocus();
        hideSystemUi();
    }

    private void tryManual(String ip) {
        final int request = ++connectionGeneration;
        status.setText("Kapcsolódás: " + ip + " …");
        new Thread(() -> {
            boolean ok = ping(ip, 1500);
            ui.post(() -> {
                if (request != connectionGeneration) return;
                if (ok) open(ip);
                else status.setText("Nem válaszol: " + ip + "\nFut a gépen a RaceDesk-Engineer? Engedélyezted a tűzfalon?");
            });
        }).start();
    }

    private void startSearch() {
        final int request = ++connectionGeneration;
        new Thread(() -> {
            String found = null;
            String last = prefs().getString("host", "");
            if (!last.isEmpty() && ping(last, 800)) found = last;
            if (found == null) found = scan();
            final String f = found;
            ui.post(() -> {
                if (request != connectionGeneration) return;
                if (f != null) open(f);
                else {
                    status.setText("Nem találom a gépet. 5 másodperc múlva újra keresem…");
                    ui.postDelayed(() -> {
                        if (request == connectionGeneration && currentHost == null && panel.getVisibility() == View.VISIBLE) startSearch();
                    }, 5000);
                }
            });
        }).start();
    }

    /** A saját hálózat(ok) összes címét végigkérdezi párhuzamosan. */
    private String scan() {
        List<String> prefixes = new ArrayList<>();
        try {
            for (NetworkInterface ni : Collections.list(NetworkInterface.getNetworkInterfaces())) {
                if (!ni.isUp() || ni.isLoopback()) continue;
                for (InetAddress a : Collections.list(ni.getInetAddresses())) {
                    if (a instanceof Inet4Address && a.isSiteLocalAddress()) {
                        String ip = a.getHostAddress();
                        String pre = ip.substring(0, ip.lastIndexOf('.') + 1);
                        if (!prefixes.contains(pre)) prefixes.add(pre);
                    }
                }
            }
        } catch (Exception ignored) { }
        if (prefixes.isEmpty()) return null;
        AtomicReference<String> hit = new AtomicReference<>(null);
        ExecutorService pool = Executors.newFixedThreadPool(48);
        for (String pre : prefixes) {
            for (int i = 1; i < 255; i++) {
                final String ip = pre + i;
                pool.execute(() -> {
                    if (hit.get() == null && ping(ip, 700)) hit.compareAndSet(null, ip);
                });
            }
        }
        pool.shutdown();
        try { pool.awaitTermination(20, TimeUnit.SECONDS); } catch (InterruptedException ignored) { }
        pool.shutdownNow();
        return hit.get();
    }

    static boolean ping(String ip, int timeoutMs) {
        HttpURLConnection c = null;
        try {
            c = (HttpURLConnection) new URL("http://" + ip + ":" + PORT + "/ping").openConnection();
            c.setConnectTimeout(timeoutMs);
            c.setReadTimeout(timeoutMs);
            if (c.getResponseCode() != 200) return false;
            byte[] buf = new byte[16];
            InputStream in = c.getInputStream();
            int n = in.read(buf);
            return n >= 7 && new String(buf, 0, n, "UTF-8").startsWith("PITWALL");
        } catch (Exception e) {
            return false;
        } finally {
            if (c != null) c.disconnect();
        }
    }

    @Override
    public boolean dispatchKeyEvent(KeyEvent e) {
        if (web.getVisibility() == View.VISIBLE && e.getAction() == KeyEvent.ACTION_DOWN) {
            switch (e.getKeyCode()) {
                case KeyEvent.KEYCODE_DPAD_RIGHT:
                case KeyEvent.KEYCODE_MEDIA_FAST_FORWARD:
                case KeyEvent.KEYCODE_CHANNEL_UP:
                    web.evaluateJavascript("window.pitwallKey && pitwallKey(1)", null);
                    return true;
                case KeyEvent.KEYCODE_DPAD_LEFT:
                case KeyEvent.KEYCODE_MEDIA_REWIND:
                case KeyEvent.KEYCODE_CHANNEL_DOWN:
                    web.evaluateJavascript("window.pitwallKey && pitwallKey(-1)", null);
                    return true;
                case KeyEvent.KEYCODE_DPAD_UP:
                    web.evaluateJavascript("window.pitwallSel && pitwallSel(-1)", null);
                    return true;
                case KeyEvent.KEYCODE_DPAD_DOWN:
                    web.evaluateJavascript("window.pitwallSel && pitwallSel(1)", null);
                    return true;
                case KeyEvent.KEYCODE_DPAD_CENTER:
                case KeyEvent.KEYCODE_ENTER:
                case KeyEvent.KEYCODE_NUMPAD_ENTER:
                    web.evaluateJavascript("window.pitwallOk && pitwallOk()", null);
                    return true;
                case KeyEvent.KEYCODE_MENU:
                    showSearch("Másik gép keresése…", true);
                    return true;
                default:
                    break;
            }
        }
        return super.dispatchKeyEvent(e);
    }

    @Override
    protected void onDestroy() {
        connectionGeneration++;
        if (tts != null) tts.shutdown();
        super.onDestroy();
    }

    @Override
    public void onWindowFocusChanged(boolean hasFocus) {
        super.onWindowFocusChanged(hasFocus);
        if (hasFocus) hideSystemUi();
    }
}
