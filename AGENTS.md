# User preferences for this firmware project

- For future firmware changes and releases, the setup Wi-Fi AP password must be
  `12345678`, as requested by the user on 2026-10-29. The current setup portal
  shares that password with its `admin` login.
- Matter commissioning passcodes are separate and must continue to be generated
  per device; the AP password is not a Matter pairing code.
- Keep each board's issued Matter pairing identity stable across reboots,
  normal firmware updates, and the BOOT 10-second factory reset. Preserve the
  independent identity partition and migrate older identities before erasing
  default NVS. Never include per-board commissioning data in shared BINs or ZIPs.
- Preserve historical release files. Build fixes into a new versioned release.
