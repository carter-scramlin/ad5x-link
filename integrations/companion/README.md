# Orca companion (development fallback)

This is an explicit-export uploader, **not an Orca plugin** and not a post-processing hook. No installed Orca release has yet been verified. It never sends printer commands and does not implement Moonraker compatibility endpoints.

1. Export the desired plate explicitly in Orca.
2. Pair a scoped application client in AD5X Link (or use the private bootstrap administrator token during development).
3. Install the pinned API requirements in a virtual environment, which includes `httpx`.
4. Supply `AD5X_TOKEN` privately through your shell environment; do not put it in command arguments, Git, screenshots or shell history.
5. Run:

```sh
python integrations/companion/ad5x_upload.py --server http://YOUR_UMBREL_IP:8393 exported_plate.gcode
```

The destination is the app library, **not the printer**. Open the app Library afterwards. Prepare/Print and shared mapping confirmation remain unavailable until transactional print start is implemented and hardware-verified. No physical job starts through this companion.

HTTP is accepted only for an explicit private LAN address or localhost. For remote use, use an already trusted HTTPS private origin. Redirects are not followed with the bearer token. Server-side content inspection, not filename extension, determines support.

Installation: copy this Python file or run it from this repository. Uninstallation: remove that copy; revoke its client token in the server. It makes no Orca installation changes.
