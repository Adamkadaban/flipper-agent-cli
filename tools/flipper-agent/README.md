# Flipper Agent

Run JavaScript on a USB-connected Flipper Zero and get a JSON result on the host. The host calls Unleashed's existing `storage` and `js` commands. No screenshots, button presses, firmware build, or network service are needed. Close qFlipper and other serial clients first.

## Run a script

From `tools/flipper-agent` on a Linux host with `uv`, a working SD card, and permission to open the Flipper's USB serial port:

```sh
uv run flipper-agent info
uv run flipper-agent run examples/public-files.js \
  --input '{"steps":[{"op":"select","app":"demo"},{"op":"read","file":1}]}'
```

The second command returns `{"result":[{"selected":true},{"text":"Flipper demo"}]}`. Edit the example and rerun. The device starts a fresh mJS interpreter each time. The example is an **in-memory fixture**, not NFC tag emulation: no RF, APDUs, keys or DESFire authentication are involved.

Write a single UTF-8 `.js` file defining `function main(input)`. The argument is a JSON object; return a string, signed 32-bit integer, boolean, null, array or object. Use `print()` for diagnostics and `die("reason")` for errors. The CLI emits one result on stdout, or an error on stderr with a nonzero exit status. From Python, use `flipper_agent.device.run_script(source, args)` to receive the result directly.

Only run **trusted scripts**. They have the same privileges as other Flipper JS scripts; this is not a sandbox. The host verifies the uploaded bytes before launch and normally removes its randomly named script from `/ext/apps_data` afterward. If USB disconnects mid-transfer, an error identifies the possible leftover file. The runner does not close other apps. Limits: 8 KiB source, 2 KiB input, eight levels of nesting, 128 result values, 10 seconds of execution by default (`--timeout` up to 60). If multiple Flippers are connected, specify `--port` before the subcommand.

## MCP

Use the local **stdio** transport. Set the MCP client's executable to `uv` and its arguments to:

```text
--directory /absolute/path/to/tools/flipper-agent run --locked flipper-agent mcp
```

By default only `flipper_info` is exposed. To expose `flipper_run`, append `--script /absolute/path/to/reviewed.js`. The server reads this file **once at startup**. The client supplies JSON data, not code, device commands or host file paths. Restart the server to approve new code, or use `flipper-agent run` directly while iterating.

## Native apps without a firmware update

The [Agent Probe FAP](../../applications_user/agent_probe/) demonstrates headless native deployment. It exposes `describe` and `status` and never uses the radio. In a **full firmware checkout matching the device**, place its directory under `applications_user/` and run `./fbt fap_agent_probe`. This builds the app, not a firmware image. Use `unlshd-079` for API 78.1 and `unlshd-097` for API 88.30. On a fresh `079` checkout, if the build reports missing protobuf version tags, fetch the upstream tag pinned to that submodule commit: `git -C assets/protobuf fetch https://github.com/flipperdevices/flipperzero-protobuf.git tag 0.24`.

From `tools/flipper-agent`, with the resulting `.fap` on the USB host:

```sh
uv run flipper-agent native /path/to/agent_probe.fap --sha256 APPROVED_DIGEST
uv run flipper-agent native /path/to/agent_probe.fap --sha256 APPROVED_DIGEST --method status
```

Replace `APPROVED_DIGEST` with the SHA-256 of the specific build you reviewed. This pin identifies bytes, not a trusted publisher. Native apps have firmware-level privileges. The host checks the ELF manifest, device target and SDK before writing; it won't start a plugin, overwrite a corrupt cache entry, or interrupt a foreground app. The first call stages and verifies the binary on SD. Subsequent calls reuse the verified copy. No network daemon, UI input, or firmware flash is needed.

The first command calls `describe` and returns the available methods; `status` returns the kernel tick and free heap. For MCP, append `--native /path/to/agent_probe.fap --sha256 APPROVED_DIGEST` to the server arguments. Only the pinned bytes and the two diagnostics methods are exposed, not arbitrary binaries or loader commands.

To add a capability, use Agent Probe as a template, give the app its own `appid` and entry point, implement a method, and build just that app with `./fbt fap_YOUR_APPID`. The CLI can call it with `native ... --method METHOD`. To expose it to MCP, add `--native-method METHOD` at startup (repeat for more methods). `native_invoke` accepts only those names on the pinned build. After changing the app, approve its new digest and restart the MCP server. This works for functions exported by the installed firmware SDK; a FAP cannot add missing firmware exports.

**Contract for other native apps:** the loader passes a 24-character lowercase hex request ID, a space, and one method name. Methods take no parameters in v1. The app writes one UTF-8 JSON object (at most 4096 bytes) to `/ext/apps_data/flipper_agent/REQUEST_ID.json`, closes it, and exits. Return `{"v":1,"id":"REQUEST_ID","result":...}` or `{"v":1,"id":"REQUEST_ID","error":"reason"}`. The host checks the ID and removes the reply. A timeout does not forcibly kill the app. Each installed build remains at `/ext/apps_data/flipper_agent/SHA256.fap`; remove only obsolete builds when idle.

To include the device-backed native tests, set both `FLIPPER_TEST_FAP` to the compiled Agent Probe path and `FLIPPER_FAP_SHA256` to its approved digest. This checks method discovery, an unsupported method, and a subsequent successful call on the same hardware.

## Optional on-device agent bridge

The fork's `agent-097` branch adds one SD-loadable CLI plugin on top of [`unlshd-097`](https://github.com/DarkFlippers/unleashed-firmware/releases/tag/unlshd-097). **This plugin is not needed for script execution.** From a full checkout, build with `./fbt fap_cli_agent`. On matching `unlshd-097` firmware, install the resulting plugin as `/ext/apps_data/cli/plugins/cli_agent.fal`, then run `reload_ext_cmds` in the device CLI. Do not install the plugin on older firmware lacking the CLI plugin ABI.

`uv run flipper-agent status` enters `agent`, waits for a versioned JSON greeting, and requests battery percentage, charging state, free heap bytes and kernel tick count. For other clients: after the greeting send the literal JSON string `"status"` followed by LF; send `"exit"` followed by LF to close. Requests are processed in order, one reply per line. Malformed lines yield an error. EOF and Ctrl+C end the session.

### Read a public DESFire demo file over NFC

Install the matching `097` plugin as described above. No custom firmware build is needed on `097`: its SDK already exports `iso14443_4a_listener_send_block()`. The plugin answers the reader locally, not through a host round trip. It implements native and ISO-wrapped GetVersion (three frames), GetApplicationIDs, SelectApplication, GetFileIDs, GetFileSettings and ReadData for one fixed demo application. It has no keys, authentication, secure messaging, write commands, or card-dump input.

Run `uv run flipper-agent bridge`. Enter each line below as a JSON string, leaving the process running between lines:

1. Send `"nfc.emulate.start"`. An idle Flipper replies `{"active":true,"aid":"44454D","file":1}`. Keep the same USB session open and present the Flipper to the reader.
2. Send `"nfc.apdu.events"` to drain command names, request and response lengths, numeric DESFire status, and whether the reply was sent. The queue holds 16 events; `dropped` counts omitted events since the last drain. No reader payloads are retained.
3. Send `"nfc.emulate.stop"` to release NFC. Remaining events can be drained until the next start or session exit. Close stdin to leave the bridge. From Python, use `with flipper_agent.device.agent_bridge(port) as bridge:` and `bridge.call("nfc.emulate.start")` etc. Leaving the session also stops its listener.

**Pixel reader check (no root required):** use Android's `NfcAdapter.enableReaderMode` with `FLAG_READER_NFC_A | FLAG_READER_SKIP_NDEF_CHECK`. In `onTagDiscovered`, connect one `IsoDep` instance and send these two byte arrays with `transceive()` before closing it. Keep the devices together across both calls. The demo is not NDEF, so merely seeing a tag notification is not a pass.

The [test-only Android reader](examples/pixel-reader/) does this without root, network access, or NDEF. With JDK tools, Android SDK Platform 35, and Build Tools 35.0.0 installed, run the following from `tools/flipper-agent`. Keep the Pixel unlocked and aligned with the Flipper. The test owns the USB bridge, so close any interactive bridge first.

```sh
ANDROID_HOME=/path/to/android-sdk python3 examples/pixel-reader/build.py dist/pixel-demo-reader.apk
adb install -t dist/pixel-demo-reader.apk
FLIPPER_TEST_PIXEL=1 uv run --locked pytest -q tests/test_pixel.py
```

Each build uses a temporary test signing key. To replace or remove this specific test app, run `adb uninstall org.flipperagent.demoreader`. The hardware test itself does not install firmware or apps. It requires a fresh reader-side success for its run, then stops the listener and checks the corresponding device events.

This check passed over RF on a Pixel 7 Pro with a Flipper running `unlshd-097e` (API 88.30). If it times out, the failure includes both the Pixel log and the Flipper events. `READY` without `DETECTED` means Android did not deliver a tag to the reader app during that run; try repositioning the two devices. `DETECTED: other UID, ignored` means a tag was discovered, but the app intentionally sent it no commands.

```text
SelectApplication   90 5A 00 00 03 4D 45 44 00
Expected            91 00
ReadData (file 1)   90 BD 00 00 07 01 00 00 00 00 00 00 00
Expected            46 6C 69 70 70 65 72 20 64 65 6D 6F 91 00
```

The last reply is the twelve ASCII bytes `Flipper demo` followed by the success status. AID `44454D` is encoded least significant byte first on the wire. The host test suite exercises the same C responder and these vectors without RF; only a separate reader receiving this reply verifies the radio path.

## Compatibility and prior art

The headless script path was exercised on `unlshd-079e` (API 78.1). On newer releases the JS command and its matching SD resources must be installed. The host does not flash either device or require a second NFC reader.

[Existing Flipper MCP servers](https://github.com/yairhdz24/flipper-mcp) already cover file transfer and app launch. [uFBT](https://github.com/flipperdevices/flipperzero-ufbt) is useful when an operation needs native code instead of JS. The [Unleashed listener registry](https://github.com/DarkFlippers/unleashed-firmware/blob/unlshd-097/lib/nfc/protocols/nfc_listener_defs.c) distinguishes Type 4 NDEF support from a dedicated DESFire listener. This project does not implement a credential emulator or a live APDU relay.

Run `uv run pytest` for host tests. Set `FLIPPER_TEST_USB=1` to include the on-device round trip when a Flipper is connected and idle.
