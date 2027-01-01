# Operations

## Test gate

The Home Assistant harness imports `fcntl`, so the suite runs in WSL Ubuntu
with Python 3.14.2 or later, never on the Windows host:

```bash
wsl -e bash -lc 'cd /mnt/c/Users/<you>/repos/ha_int_mdm && ~/mdmvenv/bin/python -m pytest tests -q'
```

Venv: `python3.14 -m venv ~/mdmvenv && ~/mdmvenv/bin/pip install -r requirements_test.txt`.
The harness is `pytest-homeassistant`, released from core with the same version
number; its pin 2026.12.0 installs core 2026.12.0, and CI asserts that version
and Python 3.14.2 or later. Build a fresh venv rather than upgrading one that
still holds the frozen community `pytest-homeassistant-custom-component`: both
supply the same fixtures and must never be installed together.
The full gate is `ruff check`, `ruff format --check`, `mypy --python-version 3.14
custom_components/local_mdm/`, `pytest tests`, and
`python scripts/build_release_artifacts.py --validate-only`.

`tests/test_api.py` opens real sockets on localhost against an aiohttp test
server; it requests the harness's `socket_enabled` fixture for that.

`android.yml` compiles the debug APK on every pull request and push to `main` with the committed
wrapper (Gradle 9.7.1) on Temurin JDK 21 and checks the Gradle `versionName`
against the manifest. It is not a required check yet; add it to protection
after it has been green for a few merges. Locally: `cd android && ./gradlew
assembleDebug` with `JAVA_HOME` pointing at the Android Studio JBR.

## Release path

A merge to `main` is the release. `release.yml` reruns the test and validate
workflows, validates that `manifest.json` and `android/app/build.gradle.kts`
carry the same CalVer, builds `local_mdm.zip` deterministically, attaches an
SPDX SBOM, checksums, and provenance attestations, and publishes the tag
`vYYYY.MM.DD.N`. `prepare-release.yml` then opens the next bump PR through
the release GitHub App when a release-bearing path
(`custom_components/local_mdm`, `android`) changed. The App variable
`RELEASE_AUTOMATION_CLIENT_ID` and secret `RELEASE_AUTOMATION_PRIVATE_KEY`
must be set on the repository; the workflow fails before changing anything if
they are missing.

Verify a release:

```bash
gh release download v2026.09.10.1 -R trooperthorn/ha_int_mdm -p local_mdm.zip -p SHA256SUMS
sha256sum --check SHA256SUMS --ignore-missing
gh attestation verify local_mdm.zip -R trooperthorn/ha_int_mdm
```

The release job also builds the DPC and attaches `local-mdm-debug.apk`,
signed with the fleet keystore held in the `ANDROID_DEBUG_KEYSTORE_B64`
repository secret (base64 of `~/.android/debug.keystore`). The job fails
rather than publish a differently signed APK when the secret is missing;
the signer digest is printed in the job summary.

## Branch protection

Applied after the first green run on `main`, naming the job display names:
`pytest (Python 3.14)`, `HACS validation`, `hassfest (manifest sanity)`,
`CodeQL (python)`, `Python static security checks`. Strict, enforce admins,
conversation resolution, no force push, no deletion, zero required approvals.

## Runtime knobs

| Where | Knob | Effect |
| --- | --- | --- |
| Options flow | Poll interval (10 to 3600 s) | Fallback poll when a push is missed; entry reloads on save |
| Tablet app | Generate a new pairing token | Invalidates the old token; Home Assistant asks for reauth on the next request |
| `MdmService.PORT` | 8484 | Compile-time; change both sides together |
| `HEARTBEAT_MS` | five minutes | Unsolicited report cadence from the tablet |

## When a tablet's address changes

Settings, Devices & services, Local MDM, the three-dot menu of the tablet's
entry, **Reconfigure**. Enter the new address and leave the token empty. The
new address is saved only when the device there accepts the token and reports
this entry's device id, so a mistyped address changes nothing. The entry,
its entities, the webhook and the policy on the tablet are kept.

Fill in the token only when it was also regenerated on the tablet: the reauth
prompt tries the stored address, so it cannot fix both at once.

Do not remove the entry to change an address. Home Assistant holds the only
copy of the token outside the tablet, and adding the tablet again needs that
token. If kiosk mode or an allowlist hides the Local MDM app, the token cannot
be read from the screen, and Home Assistant can no longer turn the policy off.

When UniFi knows the tablet's MAC, the entry follows a new address by itself
(docs/onboarding.md, section 5). That does not work when the tablet rejoined
with another MAC, for example a randomized one. Reconfigure records the MAC
UniFi reports at the new address, so later moves are followed again.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Setup says cannot connect | `curl -H "Authorization: Bearer <token>" http://<tablet>:8484/v1/status` from the Home Assistant host |
| Tablet unreachable after its address changed | Reconfigure the entry with the new address; see "When a tablet's address changes" |
| Entry loaded, `last_report` never updates | The webhook URL has not reached the tablet yet; it is resent on the tablet's next answer. If it persists, look at `adb logcat -s LocalMdm.Http LocalMdm.Webhook` |
| Switch change refused with "current policy is unknown" | The tablet has not answered since Home Assistant started; nothing is sent until its applied policy has been read, so an offline start cannot turn its policies off |
| No "Pick the tablet from UniFi Network" choice | The UniFi client is not named `Room-Tab`, is not connected (the UniFi tracker has no IP), or its MAC is already paired |
| Log says "Tablet moved from ... (found through UniFi)" | The UniFi reservation is missing or the tablet is on a random MAC; see docs/onboarding.md, "Address plan" |
| Switch turns on, enforced sensor stays off | Read the switch's `enforcement` attribute: `refused` means not Device Owner, `failed` means a platform exception in `adb logcat -s LocalMdm.Policy` |
| `last_report` stops updating | The tablet's report is not reaching the webhook: wrong internal URL, or the source address is not local. Reload the entry to resend the URL |
| Reauth prompt after rotating the token | Expected; enter the new token |
| Kiosk switch refuses to turn on | The kiosk packages text entity is empty; set at least one package name |
