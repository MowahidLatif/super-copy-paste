# Trial, payment and licensing

Status: **not built yet** in any edition. This is the plan every edition follows.

## Plans

| Plan | Website (direct editions) | Mac App Store |
|---|---|---|
| Lifetime | $20 one-time | $19.99 non-consumable in-app purchase |
| Yearly | $10/year | $9.99/year auto-renewing subscription |

## Trial

- **LIC-1** 7 days of full use from the first launch on a computer. No account, email or card.
- **LIC-2** After the trial, **paste is locked**: paste hotkeys show "Your trial ended"
  (pop-up + window banner with Buy). Store, the window, history and slots keep working,
  so nobody loses data.
- **LIC-3** *One trial per computer (direct editions).* On first launch, the app
  computes a device id = SHA-256(OS machine id + app salt) (macOS IOPlatformUUID,
  Windows MachineGuid, Linux /etc/machine-id) and registers "trial started at T" with the
  license server. Reinstalling or installing another direct edition on the same computer
  gets the existing trial.
- **LIC-4** A local copy of the trial start survives uninstalling: macOS Keychain,
  Windows registry (HKCU), Linux data folder. If the server can't be reached, use the
  local copy and retry later. Never block use because the server is down.
- **LIC-5** Mac App Store: use Apple's mechanism (subscription introductory offer, or a
  $0 trial in-app purchase), which Apple limits per Apple ID.
- **LIC-6** Don't fight determined users (VMs, wiped machines). The goal is to stop
  casual resets, nothing more.

## Buying (direct editions)

- **LIC-7** Buy button in the window/menu → checkout (Lemon Squeezy, merchant of record:
  handles tax, receipts, license keys). The checkout carries the device id.
- **LIC-8** After payment the app unlocks itself (it polls the license server for its
  device id, or receives a `supercopypaste://activate?key=…` link from the success
  page). The user doesn't paste anything.
- **LIC-9** Lemon Squeezy emails the receipt and the license key automatically, as a
  backup (new computer, reinstall). "Enter license key" activates it.
- **LIC-10** One key works on every direct edition (macOS Direct, Windows, Linux).
  - Yearly: up to **2 devices** (activations).
  - Lifetime: up to **5 devices** (activations); all future updates included.
  "Deactivate this computer" frees a seat.
- **LIC-11** Validate on launch and every few days; work offline for 14 days after the
  last successful check.
- **LIC-12** Yearly: when the subscription ends, the key expires and LIC-2 applies again.

## Buying (Mac App Store)

- **LIC-13** StoreKit 2 only (Apple's rules): Buy → Apple sheet → unlocked. "Restore
  purchases" in Settings. App Store purchases don't create website keys and website keys
  don't unlock the App Store edition.

## License server (`web/`)

Small service: trial registry (device id → first seen), license activation/validation
(proxying Lemon Squeezy's license API), activation by device id after checkout,
webhooks for subscription changes. Stores no slot data, ever.
