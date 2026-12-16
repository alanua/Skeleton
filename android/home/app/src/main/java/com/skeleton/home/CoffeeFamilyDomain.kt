package com.skeleton.home

/** Pure, local family-coffee domain. It deliberately has no Android or appliance dependency. */
internal object CoffeeFamilyDomain {
    const val MAX_MEMBERS = 12
    const val MAX_RATINGS = 1_000

    data class Member(
        val id: String,
        val displayName: String,
        val caffeineAllowed: Boolean = true,
    )

    data class Recipe(
        val id: String,
        val name: String,
        val coffeeGrams: Double,
        val waterGrams: Double,
        val caffeineFree: Boolean = false,
    )

    data class Rating(
        val memberId: String,
        val recipeId: String,
        val score: Int,
        val ratedAtEpochMs: Long,
    )

    data class Family(
        val members: List<Member> = emptyList(),
        val recipes: List<Recipe> = emptyList(),
        val ratings: List<Rating> = emptyList(),
        val nextMemberId: String? = null,
    )

    sealed interface Result<out T> {
        data class Success<T>(val value: T) : Result<T>
        data class Rejected(val reason: String) : Result<Nothing>
    }

    data class RecipeScore(val recipe: Recipe, val averageScore: Double, val ratingCount: Int)

    /** 1. Add a distinct, normalized family member without silently replacing anybody. */
    fun addMember(family: Family, member: Member): Result<Family> {
        val normalized = member.copy(id = member.id.trim(), displayName = member.displayName.trim())
        if (normalized.id.isEmpty()) return Result.Rejected("member_id_blank")
        if (normalized.displayName.isEmpty()) return Result.Rejected("member_name_blank")
        if (normalized.displayName.length > 80) return Result.Rejected("member_name_too_long")
        if (family.members.size >= MAX_MEMBERS) return Result.Rejected("member_limit")
        if (family.members.any { it.id == normalized.id }) return Result.Rejected("duplicate_member_id")
        return Result.Success(family.copy(members = family.members + normalized))
    }

    /** 2. Record one member's rating only when all references and values are valid. */
    fun recordRating(family: Family, rating: Rating): Result<Family> {
        if (rating.score !in 1..5) return Result.Rejected("rating_out_of_range")
        if (rating.ratedAtEpochMs <= 0) return Result.Rejected("rating_time_invalid")
        if (family.members.none { it.id == rating.memberId }) return Result.Rejected("member_not_found")
        val recipe = family.recipes.firstOrNull { it.id == rating.recipeId }
            ?: return Result.Rejected("recipe_not_found")
        val member = family.members.first { it.id == rating.memberId }
        if (!member.caffeineAllowed && !recipe.caffeineFree) {
            return Result.Rejected("caffeine_not_allowed")
        }
        if (family.ratings.size >= MAX_RATINGS) return Result.Rejected("rating_limit")
        return Result.Success(family.copy(ratings = family.ratings + rating))
    }

    /** 3. Recommend from a member's complete history; another member's ratings never leak in. */
    fun recommendForMember(family: Family, memberId: String): RecipeScore? {
        val member = family.members.firstOrNull { it.id == memberId } ?: return null
        return rankedRecipes(family, setOf(member.id), member).firstOrNull()
    }

    /**
     * 4. Choose a shared recipe using one latest vote per member. This prevents a prolific
     * rater from outweighing the rest of the family. Ties are deterministic.
     */
    fun recommendForFamily(family: Family, participatingMemberIds: Set<String>): RecipeScore? {
        if (participatingMemberIds.isEmpty()) return null
        if (!participatingMemberIds.all { id -> family.members.any { it.id == id } }) return null
        val participants = family.members.filter { it.id in participatingMemberIds }
        val requireCaffeineFree = participants.any { !it.caffeineAllowed }
        val latestVotes = family.ratings
            .filter { it.memberId in participatingMemberIds }
            .groupBy { it.memberId to it.recipeId }
            .mapNotNull { (_, votes) -> votes.maxWithOrNull(compareBy<Rating> { it.ratedAtEpochMs }.thenBy { it.score }) }
        return scores(family.recipes.filter { !requireCaffeineFree || it.caffeineFree }, latestVotes).firstOrNull()
    }

    /** 5. Advance serving responsibility in stable member order, surviving removals safely. */
    fun advanceTurn(family: Family): Result<Family> {
        if (family.members.isEmpty()) return Result.Rejected("no_members")
        val currentIndex = family.members.indexOfFirst { it.id == family.nextMemberId }
        val nextIndex = if (currentIndex < 0) 0 else (currentIndex + 1) % family.members.size
        return Result.Success(family.copy(nextMemberId = family.members[nextIndex].id))
    }

    private fun rankedRecipes(family: Family, memberIds: Set<String>, member: Member): List<RecipeScore> {
        val recipes = family.recipes.filter { member.caffeineAllowed || it.caffeineFree }
        return scores(recipes, family.ratings.filter { it.memberId in memberIds })
    }

    private fun scores(recipes: List<Recipe>, ratings: List<Rating>): List<RecipeScore> = recipes
        .mapNotNull { recipe ->
            val votes = ratings.filter { it.recipeId == recipe.id }
            if (votes.isEmpty()) null
            else RecipeScore(recipe, votes.map { it.score }.average(), votes.size)
        }
        .sortedWith(
            compareByDescending<RecipeScore> { it.averageScore }
                .thenByDescending { it.ratingCount }
                .thenBy { it.recipe.id },
        )
}
