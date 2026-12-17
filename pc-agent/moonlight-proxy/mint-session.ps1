# MoonlightWeb pairing PIN (Dec 17, 2026, per Andrew).
#
# History: Dec 16 this script minted one shared streaming session that
# the Caddy proxy injected for every tailnet visitor, so hub taps needed
# no PIN. That broke Dec 17 on Andrew's iPhone: MoonlightWeb MW-BIND
# binds a session to the first browser pairing key registered on it, so
# other browsers sharing the injected cookie were refused at stream
# launch ("This host refused this browser, so the stream was not
# started. Pair it again with a PIN.") even though auth/status said
# authenticated. The proxy now injects nothing; each browser keeps its
# own session cookie and pairs once.
#
# So this script now just generates and prints a fresh PIN. Enter it on
# the device asking (keep "Keep me signed in" checked); that device then
# goes straight in from the hub for the session's ~90-day life. Run it
# again any time a new browser/device needs pairing. Generating a PIN
# invalidates any previously handed-out PIN. The monthly
# MoonlightWebSessionRefresh task that re-ran the old mint is disabled.
# Never commit or publish a PIN.

$ErrorActionPreference = 'Stop'

# Admin key (localhost only, regenerated each MoonlightWeb start).
$adminKey = (curl.exe -sk https://127.0.0.1/api/admin/token | ConvertFrom-Json).token
if (-not $adminKey) { throw 'no admin token - is MoonlightWeb running?' }

$pin = (curl.exe -sk -X POST -H 'Content-Type: application/json' `
  -H "X-MW-Admin-Key: $adminKey" -d '{}' `
  https://127.0.0.1/api/admin/pin/generate | ConvertFrom-Json).pin
if ($pin -notmatch '^\d{6}$') { throw 'PIN generate failed' }

Write-Output $pin
