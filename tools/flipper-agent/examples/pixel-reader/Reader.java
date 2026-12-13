package org.flipperagent.demoreader;

import android.app.Activity;
import android.nfc.NfcAdapter;
import android.nfc.Tag;
import android.nfc.tech.IsoDep;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;
import android.view.WindowManager;
import java.io.IOException;
import java.util.Arrays;
import java.util.concurrent.atomic.AtomicBoolean;

public final class Reader extends Activity implements NfcAdapter.ReaderCallback {
    private static final String LOG = "FlipperDemoReader";
    private static final byte[] UID = {2, 'F', 'Z', 'D', 'E', 'M', 'O'};
    private static final byte[] SELECT = {(byte) 0x90, 0x5A, 0, 0, 3, 0x4D, 0x45, 0x44, 0};
    private static final byte[] READ = {(byte) 0x90, (byte) 0xBD, 0, 0, 7, 1, 0, 0, 0, 0, 0, 0, 0};
    private static final byte[] OK = {(byte) 0x91, 0};
    private static final byte[] EXPECTED = {
        'F', 'l', 'i', 'p', 'p', 'e', 'r', ' ', 'd', 'e', 'm', 'o', (byte) 0x91, 0
    };

    private final Handler timer = new Handler(Looper.getMainLooper());
    private final AtomicBoolean done = new AtomicBoolean();
    private final Runnable timeout = () -> result("TIMEOUT: no completed demo read in 30 seconds");
    private NfcAdapter nfc;

    @Override
    protected void onResume() {
        super.onResume();
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        nfc = NfcAdapter.getDefaultAdapter(this);
        if (nfc == null || !nfc.isEnabled()) {
            result("FAIL: NFC unavailable");
            return;
        }
        nfc.enableReaderMode(this, this,
            NfcAdapter.FLAG_READER_NFC_A | NfcAdapter.FLAG_READER_SKIP_NDEF_CHECK, null);
        report("READY: waiting for the fixed demo card");
        timer.postDelayed(timeout, 30000);
    }

    @Override
    protected void onPause() {
        timer.removeCallbacks(timeout);
        if (nfc != null) nfc.disableReaderMode(this);
        super.onPause();
    }

    @Override
    public void onTagDiscovered(Tag tag) {
        if (done.get()) return;
        boolean matches = Arrays.equals(tag.getId(), UID);
        report(matches ? "DETECTED: demo UID" : "DETECTED: other UID, ignored");
        if (!matches) return;
        String outcome;
        try (IsoDep card = IsoDep.get(tag)) {
            if (card == null) {
                outcome = "FAIL: demo UID found without ISO-DEP";
            } else {
                card.connect();
                if (!Arrays.equals(card.transceive(SELECT), OK)) {
                    outcome = "FAIL: SelectApplication response mismatch";
                } else if (!Arrays.equals(card.transceive(READ), EXPECTED)) {
                    outcome = "FAIL: ReadData response mismatch";
                } else {
                    outcome = "PASS: read Flipper demo from file 1";
                }
            }
        } catch (IOException e) {
            outcome = "FAIL: " + e.getClass().getSimpleName();
        }
        result(outcome);
    }

    private void result(String message) {
        if (done.compareAndSet(false, true)) {
            report(message);
            runOnUiThread(this::finish);
        }
    }

    private void report(String message) {
        Log.i(LOG, getIntent().getIntExtra("run", 0) + " " + message);
    }
}
