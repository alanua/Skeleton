# EXO Coffee adaptation engine v1

Status: source-only, local, deterministic policy. This change does not install,
publish, sign, deploy, execute on a device, or invoke REA.

`CoffeeAdaptationEngine` turns one human tasting observation into at most one
small recipe adjustment. Sour and bitter move the ordinal grind setting one
step finer or coarser. Weak and strong move coffee dose by 0.5 g. Too-cold and
too-hot move water temperature by 1 °C. Balanced coffee is unchanged. Changing
one variable at a time keeps the next brew useful as evidence.

Inputs and results are immutable values. The engine is pure Kotlin and has no
Android, UI, persistence, clock, random, network, sensor, BLE, appliance, Home
Edge, or background-work dependency. Equal inputs therefore produce equal
results. It does not claim that a recommendation was applied or that a brew
was made.

The engine clamps recipe values to the existing coffee bounds: coffee
0.1–250 g, water 1–5,000 g, and temperature 0–100 °C. Its abstract grind scale
is -20 through 20, where a larger number is coarser. NaN and infinite masses
are rejected. When the requested control is already at its limit, the result
is explicitly unchanged and the stable reason code ends in `:at_limit`.

Focused Kotlin tests cover every feedback path, one-variable behavior, bounds,
invalid floating-point input, and determinism. The Python contract test also
guards the source-only purity boundary. This v1 is decision support, not a
safety system or physical coffee-machine controller.
