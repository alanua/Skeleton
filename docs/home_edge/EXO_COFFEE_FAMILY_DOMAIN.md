# EXO Coffee family history

Source-only domain for #5111. No UI, storage, network or appliance control is
included. Work uses synthetic fixtures only.

- Product identity is stable across separately identified packs. Optional GTIN
  is checked. Roast and original-scale intensity are independent facts and
  carry package/manufacturer provenance. Missing values stay missing.
- Each machine owns its active pack. The caller submits the expected revision,
  previous pack and timestamp to switch atomically. Refill keeps the pack ID.
  Hopper provenance starts unknown and has to be declared explicitly; nominal
  pack mass is not remaining stock. Persist revisions atomically at integration.
- The append-only event has an explicit machine calibration, profile, drink,
  recipe version, rating and source. An exact pack association requires a
  known hopper. A confirmed recipe lookup projects only same-profile,
  same-product, same-drink, same-machine and same-calibration observations.
- Favorites are separate product, drink and product×drink rankings. A score
  needs at least two samples to be marked sufficient. Equal means remain tied.
  Missing ratings are not dislikes. Simulated data never ranks; unresolved
  bean association cannot affect product or product×drink rankings.

Run the Kotlin JUnit tests for behavior, not just Python source checks. The
repeat-purchase fixture checks two separate confirmed recipes for the same
product and one shared open pack. Other fixtures cover invalid/replayed
transitions, refill, ambiguous hopper, rejected and unrated observations,
calibration invalidation, provenance, simulated exclusion, ties and distinct
favorites. No physical compatibility or deployment is claimed.
