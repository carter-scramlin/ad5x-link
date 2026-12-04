# Android development APK: verified evidence and remaining acceptance

## Artifact inspected

The parent rebuilt the shared slicing UI and both APKs after the Android and web review-blocker fixes with `python3 apps/android/build.py --with-tests`; latest artifact identity (build/signature evidence only, **not device-qualified**):

- `apps/android/artifacts/ad5x-link-0.1.0-dev.1.apk`
- SHA-256 `58fac3f8bf03adb1b396efbb0df10a929414a674f21bf8aa11adcbe4713cd7e9`
- Actual package `link.ad5x.android`; launcher `link.ad5x.MainActivity`; version code `1`, version name `0.1.0-dev.1`.
- Minimum manifest API 26; target/compile API 35. API 26 is a manifest requirement, **not a tested minimum handset version**.
- `apksigner verify --verbose --print-certs` succeeded: APK Signature Scheme v2 and v3, one RSA-3072 development signer. Certificate SHA-256 `ddfc86a13f0f4b20853522294aa217e1c17e93c0e1f4b6b8e30627b4323d39e0`.
- Not a production release key; non-debuggable; backup disabled. No signing secrets are published.

The runtime is a native Java Activity with a bundled React WebView, not Capacitor and not a remote-page shell. It implements origin configuration, server-approved scoped pairing, native bearer storage/transport, document-picker handling and shared-file import code. Background notifications and QR scanning are not implemented. Rebuild after shared UI changes before release; the hash above only identifies the inspected checkpoint.

## Independently executed tests

```sh
PYTHONPATH=. .venv/bin/pytest tests/android -q
node --test tests/android/bridge.test.mjs
```

After the review-blocker fix: **9 Android Python tests passed**, **6 Node bridge tests passed**. Five Python tests compile/run real Java harnesses using Temurin JDK `21.0.13.1+2`; three are source/manifest integration contracts, and one checks build-toolchain discovery. Java harnesses exercise origin confinement, a real HTTP bearer/redirect/response-size recorder, credential-generation concurrency, actual HTTP trickle/blocked-upload cancellation with queue/worker recovery, and a controlled connection seam that reproduces cancel-before-connect. Node tests exercise bridge routing, multipart encoding, native abort/deadline forwarding, session-tagged stale-result rejection, disconnect identity and the pre-native size limit. None of these is a handset or Android WebView runtime test.

Tools used: `/opt/data/profiles/ada/tools/android/sdk`, build-tools `35.0.0`, platform `android-35`, JDK `/opt/data/profiles/ada/tools/android/jdk/jdk-21.0.13.1+2`. Put that JDK's `bin` on `PATH` when invoking `apksigner` directly; setting `JAVA_HOME` alone did not make its launcher find `java`.

## Review-blocker corrections and desktop proof

- `SessionFence` serializes generation validation **and** `vault.put` in one monitor. Reconfiguration, origin persistence changes, a newer pasted-token verification or pairing attempt, forget, pairing dismissal and destruction invalidate the prior generation. Forget/origin clear mutations share the same monitor, so an already-writing token finishes before the subsequent clear rather than resurrecting it. Delayed callbacks are generation-checked before changing the UI.
- `NativeRequests` tracks `(native-issued page session, request ID)` and the actual `FutureTask`/`Transport.Call`. Page replacement/reload, reconfiguration, disconnect and destruction cancel old work. JavaScript abort and its 45-second fallback deadline call native cancellation instead of merely forgetting the promise. Disconnect is session-tagged too, so an old document cannot clear a replacement session.
- The native **40-second overall deadline starts before worker submission**, covering pending queue time, connection, upload and response reads. Scheduled expiration cancels the future, removes queued tasks, and disconnects the live `HttpURLConnection`; monotonic deadline checks also run during streaming. A 25 ms cancellation watchdog stays armed until transport cleanup, closing a connection opened after an initial pre-connect `disconnect()` was a no-op. Direct verification/pairing transport calls have the same overall I/O deadline. The shared network pool remains **two workers plus four pending requests**, with overload rejection; HTTP policy, Keystore origin binding, 8 MiB Android import limits and INTERNET-only permission remain unchanged.
- The real Java HTTP fixture trickles bytes every 20 ms and uses a **180 ms** request deadline; a **100 ms** queued request expires without reaching the server. Two simultaneous **8 MiB** uploads to non-reading handlers are explicitly aborted, followed by a successful request. A second pair expires on **250 ms** scheduled deadlines, again followed by a successful request. The fixture also checks full-queue rejection, immediate pending-slot removal, page-session reset of active trickles, reused IDs across sessions, stale-delivery suppression and empty pending/queue state. Assertions bound recovery to short 0.8–1.5 second windows; the complete Java process is bounded to 15 seconds. No printer backend is involved.
- SDK compilation, D8, APK packaging, `apksigner` v2/v3 verification and `aapt2` manifest inspection succeeded for app and instrumentation. The build still emits Java 8 target-obsolescence warnings and existing deprecated-Android-API notes.

**Limit:** these are real desktop JVM transport/concurrency tests plus SDK build evidence, not Android runtime acceptance. Device-specific `HttpURLConnection` cancellation, WebView lifecycle, Keystore, pairing, picker/share and import behavior still require installation and execution on a stable Android device. This fix did not touch device state or attempt a printer request.

## Actual emulator/install attempt — not accepted

No `/dev/kvm` was available. The installed `ad5x-test` x86_64 AVD was started headlessly with `ANDROID_I_WANT_MY_TCG=yes`, `-accel off -gpu swiftshader -cores 2 -memory 2048 -no-snapshot -no-audio`. Its missing PulseAudio libraries were supplied from the already extracted local dependency tree, including its `pulseaudio` subdirectory. The previous interrupted agent's log only established an ADB device, not installation or launch.

This recovery attempt produced actual emulator output:

```text
INFO | Boot completed in 307321 ms
```

ADB later returned `sys.boot_completed=1`, but the guest was not stable enough to accept installation:

1. Before package-manager readiness: `cmd: Can't find service: package` and `cmd: Can't find service: activity`.
2. First streamed install attempt timed out after 180 seconds.
3. Retry after boot completion failed: `cmd: Failure calling service package: Broken pipe (32)`.
4. Guest error log showed `system_server` debuggerd/tombstoned failures, a boot-broadcast ANR in `com.android.phone`, and zygote state `stopping`.

The emulator was stopped rather than entering an indefinite restart/install loop. **APK installation, Activity launch, on-device pairing, Keystore behavior, file picker/share delivery, and on-device import are NOT verified.** No physical handset was connected. No physical printer action was requested.

## Instrumentation recovered

Added `tests/android/src/link/ad5x/SmokeInstrumentation.java`, matching the test manifest. Initial recovery compiled the instrumentation without replacing the app; the latest parent build rebuilt both the application and instrumentation APKs from current sources. Instrumentation signing verification succeeded with the same certificate.

The test is designed for a fresh disposable app installation and a real local API in **mock printer mode**, reachable at `http://10.0.2.2:PORT`. It drives native pairing, checks the bundled WebView origin, reads mock status via the native bridge, and uploads a synthetic STL using actual WebView File/FormData encoding. The fixture must explicitly approve its synthetic pairing. It does not test the Android document picker or SEND provider grants, and has **not executed successfully** because installation failed first.

```sh
adb install --no-incremental -r apps/android/artifacts/ad5x-link-0.1.0-dev.1.apk
adb install --no-incremental -r apps/android/artifacts/ad5x-link-instrumentation.apk
adb shell am instrument -w -e origin http://10.0.2.2:PORT \
  link.ad5x.android.test/link.ad5x.SmokeInstrumentation
```

Do not point this test at a real printer backend. The recovery fixture was isolated under the developer scratch directory and stopped after the failed install.

## Security boundary reviewed

- WebView permits only bundled `https://appassets.androidplatform.net` asset requests; navigation is refused, network loads/file access/content access are disabled, mixed content is blocked, cookies are disabled, SSL errors cancel, and CSP excludes frames, forms and network connections.
- Native bearer injection is confined to the configured origin and versioned relative API paths. Encoded escapes, traversal, queries, fragments and absolute URLs are refused by tested Java policy. Redirects are refused before relaying credentials.
- HTTP requires explicit user approval plus a canonical RFC1918 IPv4 literal; HTTPS uses platform trust. An Umbrel login redirect is not a usable application API origin.
- Token ciphertext uses Android Keystore AES-GCM with origin-associated data. Actual Keystore operation remains untested in this environment.
- Pairing requests read/library scopes only. The bridge is **not an endpoint-specific read/library allowlist**: it accepts supported methods on any permitted `/api/v1/` path, and server token scopes remain authoritative. Never paste an administrator/control token. This is especially important if server capabilities expand.
- Imports are capped at 8 MiB in the Android bridge/share path; URI scheme and filenames are checked. Real provider grants, picker behavior, malicious assets, lifecycle races and WebView origin isolation still require runtime acceptance; source checks are not proof against those cases.

## Build portability correction

The eager `os.environ.get('JAVA_HOME', next(glob))` fallback was reproduced by a failing regression, then replaced with lazy `discover_jdk()`. An explicit `JAVA_HOME` now bypasses local fallback discovery; absent toolchains produce an actionable error. `tests/android/test_build_portability.py` passes, and the parent rebuilt both application and instrumentation APKs with signature verification. The application must be rebuilt again after any subsequent shared-UI change; use its current `artifacts/build-info.json` and SHA256SUMS, not an older checkpoint hash above.
