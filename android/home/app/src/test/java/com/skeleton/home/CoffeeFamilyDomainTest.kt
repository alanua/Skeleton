package com.skeleton.home

import com.skeleton.home.CoffeeFamilyDomain.Family
import com.skeleton.home.CoffeeFamilyDomain.Member
import com.skeleton.home.CoffeeFamilyDomain.Rating
import com.skeleton.home.CoffeeFamilyDomain.Recipe
import com.skeleton.home.CoffeeFamilyDomain.Result
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class CoffeeFamilyDomainTest {
    private val filter = Recipe("filter", "Filter", 15.0, 250.0)
    private val decaf = Recipe("decaf", "Decaf", 15.0, 250.0, caffeineFree = true)
    private val ada = Member("ada", "Ada")
    private val ben = Member("ben", "Ben")

    @Test fun addMemberRejectsDuplicateAndPreservesExistingFamily() {
        val family = Family(members = listOf(ada))
        val result = CoffeeFamilyDomain.addMember(family, Member("ada", "Other"))
        assertEquals(Result.Rejected("duplicate_member_id"), result)
        assertEquals(listOf(ada), family.members)
    }

    @Test fun recordRatingValidatesReferencesRangeAndCaffeinePolicy() {
        val child = Member("child", "Child", caffeineAllowed = false)
        val family = Family(listOf(child), listOf(filter, decaf))
        assertEquals(Result.Rejected("caffeine_not_allowed"), CoffeeFamilyDomain.recordRating(family, Rating("child", "filter", 5, 1)))
        val accepted = CoffeeFamilyDomain.recordRating(family, Rating("child", "decaf", 5, 1))
        assertTrue(accepted is Result.Success<*>)
        assertEquals(Result.Rejected("rating_out_of_range"), CoffeeFamilyDomain.recordRating(family, Rating("child", "decaf", 6, 1)))
        assertEquals(Result.Rejected("member_not_found"), CoffeeFamilyDomain.recordRating(family, Rating("missing", "decaf", 5, 1)))
    }

    @Test fun recommendForMemberUsesOnlyThatMembersHistory() {
        val family = Family(
            listOf(ada, ben), listOf(filter, decaf),
            listOf(Rating("ada", "decaf", 5, 1), Rating("ada", "filter", 1, 2), Rating("ben", "filter", 5, 3)),
        )
        assertEquals("decaf", CoffeeFamilyDomain.recommendForMember(family, "ada")?.recipe?.id)
        assertEquals("filter", CoffeeFamilyDomain.recommendForMember(family, "ben")?.recipe?.id)
        assertNull(CoffeeFamilyDomain.recommendForMember(family, "missing"))
    }

    @Test fun recommendForFamilyCountsOneLatestVotePerMemberAndBreaksTiesById() {
        val family = Family(
            listOf(ada, ben), listOf(filter, decaf),
            listOf(
                Rating("ada", "filter", 1, 1), Rating("ada", "filter", 5, 2),
                Rating("ben", "filter", 3, 3), Rating("ada", "decaf", 4, 4),
                Rating("ben", "decaf", 4, 5),
            ),
        )
        val result = CoffeeFamilyDomain.recommendForFamily(family, setOf("ada", "ben"))
        assertEquals("decaf", result?.recipe?.id)
        assertEquals(2, result?.ratingCount)
        assertNull(CoffeeFamilyDomain.recommendForFamily(family, setOf("missing")))
    }

    @Test fun advanceTurnRotatesDeterministicallyAndRecoversStaleCursor() {
        val family = Family(listOf(ada, ben), nextMemberId = "removed")
        val first = (CoffeeFamilyDomain.advanceTurn(family) as Result.Success<Family>).value
        val second = (CoffeeFamilyDomain.advanceTurn(first) as Result.Success<Family>).value
        val third = (CoffeeFamilyDomain.advanceTurn(second) as Result.Success<Family>).value
        assertEquals("ada", first.nextMemberId)
        assertEquals("ben", second.nextMemberId)
        assertEquals("ada", third.nextMemberId)
        assertEquals(Result.Rejected("no_members"), CoffeeFamilyDomain.advanceTurn(Family()))
    }
}
