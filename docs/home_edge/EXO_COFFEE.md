# EXO Coffee — Home tab v1

The Android Home app includes a small offline Coffee tab for personal brew notes. It is appended after the existing tabs, so the established Home, Video, Devices/Scanner, and Skeleton navigation indexes and their physical-control behavior do not change.

## v1 scope

- Store up to 100 bean records and 100 recipes in the app's private `SharedPreferences` storage.
- Record bean name, roaster, origin, roast, process, and tasting notes.
- Record recipe method, coffee/water mass, temperature, grind, optional bean, ordered steps, and notes.
- Show the calculated brew ratio and allow local create, edit, and delete operations.
- Normalize lengths and numeric ranges on every save. Removing a bean preserves recipes and clears their now-invalid bean link.
- Treat missing or malformed local JSON as an empty library rather than crashing the Home shell.

## Safety and privacy boundary

Coffee v1 is a reference library only. It makes no Home Edge or internet requests, contains no credentials, and cannot start a coffee machine, heater, grinder, smart plug, or any other physical device. Temperature is a note clamped to 0–100 °C, not a control setpoint. Any future appliance control requires a separate reviewed interface and explicit physical-safety contract.

The tab uses the existing overflow menu but does not receive `HomeApi`, media endpoints, capture, Hyperion, or other physical controls. Existing navigation and media/device routes remain unchanged.
