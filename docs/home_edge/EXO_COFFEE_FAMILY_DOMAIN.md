# EXO Coffee family domain v1

Status: source-only, executable pure Kotlin domain. It performs no appliance,
network, Android, Home Edge, publication, or device operation.

This slice is family state and policy, not a generic function that reacts to
one cup. Ratings are durable domain values associated with a member and a
recipe; recommendations evaluate history; shared recommendations represent
members fairly; and serving turns survive a removed/stale cursor.

## Mandatory behavior-to-test mapping

| # | Executable behavior | Named Kotlin test |
|---|---|---|
| 1 | `addMember` adds a normalized, distinct member and rejects invalid or over-limit changes without mutation. | `addMemberRejectsDuplicateAndPreservesExistingFamily` |
| 2 | `recordRating` validates member/recipe references, score/time, bounds, and the member caffeine policy before appending. | `recordRatingValidatesReferencesRangeAndCaffeinePolicy` |
| 3 | `recommendForMember` ranks recipes only from the selected member's history and respects their caffeine policy. | `recommendForMemberUsesOnlyThatMembersHistory` |
| 4 | `recommendForFamily` uses the latest rating per member/recipe, so repeated ratings cannot create extra voting weight; ranking and ties are deterministic, and any restricted participant limits candidates to caffeine-free recipes. | `recommendForFamilyCountsOneLatestVotePerMemberAndBreaksTiesById` |
| 5 | `advanceTurn` rotates through stable member order, starts safely after a stale cursor, wraps, and explicitly rejects an empty family. | `advanceTurnRotatesDeterministicallyAndRecoversStaleCursor` |

All results are immutable. Rejections are typed stable reason codes and leave
the input value untouched. Recipe scores are computed from ratings and are not
persisted as a second source of truth.
