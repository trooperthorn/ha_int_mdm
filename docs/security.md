# Security

## Trust boundaries

| Boundary | Who can cross it | Control | Enforced or advisory |
| --- | --- | --- | --- |
| LAN to tablet port 8484 | anyone on the tablet's network segment | bearer token, constant-time compare, 64 KiB body cap | enforced by the DPC |
| LAN to Home Assistant webhook | anyone on a local network | unguessable 64-hex webhook id, `local_only`, `device_id` must match the entry | enforced by Home Assistant core and the integration |
| Home Assistant operator to tablet policy | anyone who can toggle the switches | Home Assistant's own auth and permissions | enforced by core |
| Policy content | the integration, and anything else holding the token | forbidden-key guard, kiosk-needs-a-target rule | enforced on both sides |

Transport is plain HTTP. The token protects against a casual peer on the same
VLAN, not against a peer that can capture traffic. Put tablets on a segment
where the only other talker is Home Assistant, or terminate TLS in front of
both ends. TLS on the DPC is a backlog item, not a promise.

## The network brick, and why both sides check

A Device Owner can add `DISALLOW_CONFIG_WIFI` and similar restrictions. If a
policy did that while the tablet was on the wrong network, the DPC could no
longer be reached to lift the restriction, and the user could not change
networks by hand. With `DISALLOW_DEBUGGING_FEATURES` also set, adb is gone
too, and a factory wipe is the only path back.

The integration refuses those keys in `policy.py` before building a request.
The DPC refuses the same keys in `Policy.kt` before touching
`DevicePolicyManager`. Two independent checks mean a bug or a bypass on one
side (a template calling the tablet directly, a future version of the
integration that forgets) still cannot brick a tablet. The DPC never disables
adb under any policy; that is the documented recovery path.

`factory_reset_blocked` is offered because it only blocks the Settings menu
path. The recovery-mode wipe still works, so the tablet is always recoverable
by someone with physical access, which is the intended floor.

## Wi-Fi provisioning

A Wi-Fi network is stored as a subentry of the tablet's config entry ("Add
Wi-Fi network" on the entry's page): SSID, password, and whether it is
hidden. Home Assistant keeps it in its config entry store,
`.storage/core.config_entries`, the file that already holds the pairing
token, so it is also in every Home Assistant backup. The form that changes a
stored network never sends the password back to the browser, and the
diagnostics download does not include subentries. `configure_wifi` names the
stored network, so the action call carries only that name.

Naming the network matters because Home Assistant core fires a `call_service` event
with the caller's raw action data for every action call, before the
integration's handler runs, and the recorder stores every event that its
`exclude: event_types` list does not name. A password passed in the call
would sit in the history database until the recorder purges it (after 10
days by default) and in the trace of any automation or script that made the
call. The test suite runs the recorder and asserts that the password of a
stored network appears in no recorded row, state, or attribute.

The action's `password` field still works until the Local MDM release for
Home Assistant 2027.6.0, so existing automations keep running, but every
call that passes it raises a Repairs issue saying the password was recorded.
Until such a caller is moved to a stored network, a `recorder:` block with
`exclude: event_types: [call_service]` keeps these calls out of the database,
at the cost of every other action call's history too. An open network has no
secret, so `ssid` with `hidden` remains for handing one over directly.

On the tablet, `configure_wifi` hands the network to Android's
configured-network store and returns; the DPC keeps no copy and the policy
document never contains it. The user's own Wi-Fi settings stay unlocked, and
a new network is added without dropping the current one, so a wrong password
from the control plane leaves the tablet where it was. The DPC grants itself
fine location and turns the device location toggle on, which Android requires
before any app may read the connected SSID; that is the only reason it holds
the permission.

## What this is not

- Not a defense against a hostile Home Assistant. Anyone who can call the
  switches can restrict the tablet within the allowed set.
- Not tamper evidence. The DPC keeps no audit log; Home Assistant's recorder
  history of the switches and enforced sensors is the record.
- Not a sandbox. A malicious app already on the tablet is out of scope; Device
  Owner mode with `install_apps_blocked` limits what arrives after
  provisioning.
- Not root. The DPC uses only public Device Owner APIs, so Knox attestation
  and the hardware keystore stay intact.

## Secrets in this repository

None. The pairing token exists only on the tablet and in the Home Assistant
config entry (redacted in diagnostics). Stored Wi-Fi passwords exist only in
Android's network store and in the entry's subentries, which diagnostics
leave out. Release signing for the APK is the operator's own key.
