package com.skeleton.home

/** Advisory family history only. No machine commands or invented measurements. */
internal object CoffeeFamilyDomain {
    enum class Evidence { PACKAGE, MANUFACTURER }
    enum class PackStatus { SEALED, ACTIVE, FINISHED }
    enum class Origin { REAL_MEASURED, MANUAL_REPORTED, SIMULATED }
    enum class Association { EXACT, MIXED, UNKNOWN }
    enum class Dimension { PRODUCT, DRINK, PRODUCT_DRINK }
    data class Fact(val text: String, val evidence: Evidence, val reference: String) {
        init { require(text.isNotBlank() && reference.isNotBlank()) }
    }
    data class Intensity(val value: Int, val maximum: Int, val evidence: Evidence, val reference: String) {
        init { require(maximum > 0 && value in 1..maximum && reference.isNotBlank()) }
    }
    data class Product(
        val id: String, val name: String, val brand: String? = null, val gtin: String? = null,
        val roast: Fact? = null, val intensity: Intensity? = null,
    ) {
        init { require(id.isNotBlank() && name.isNotBlank() && (gtin == null || validGtin(gtin))) }
    }
    data class Pack(val id: String, val productId: String, val nominalGrams: Int? = null) {
        init { require(id.isNotBlank() && productId.isNotBlank() && (nominalGrams == null || nominalGrams > 0)) }
    }
    data class PackEntry(val pack: Pack, val status: PackStatus, val openedAt: Long? = null, val closedAt: Long? = null)
    data class Machine(val calibration: String, val activePack: String? = null, val hopper: Association = Association.UNKNOWN)
    data class Intent(val strength: String? = null, val volume: String? = null, val milk: String? = null, val temperature: String? = null)
    data class ProfileDrink(val profile: String, val drink: String)
    data class Observation(
        val id: String, val profile: String, val machine: String, val calibration: String,
        val drink: String, val recipeVersion: String, val at: Long, val origin: Origin,
        val association: Association, val packId: String? = null, val rating: Int? = null,
        val recipeConfirmed: Boolean = false, val tasteTags: Set<String> = emptySet(),
    )
    data class State(
        val revision: Long = 0, val products: Map<String, Product> = emptyMap(),
        val packs: Map<String, PackEntry> = emptyMap(), val machines: Map<String, Machine> = emptyMap(),
        val intents: Map<ProfileDrink, Intent> = emptyMap(), val history: List<Observation> = emptyList(),
    )
    data class Key(val product: String? = null, val drink: String? = null)
    data class Score(val key: Key, val total: Long, val samples: Int, val tied: Boolean = false) {
        val mean: Double get() = total.toDouble() / samples
        val insufficientEvidence: Boolean get() = samples < 2
    }

    fun validGtin(value: String): Boolean {
        if (value.length !in setOf(8, 12, 13, 14) || value.any { it !in '0'..'9' }) return false
        val weighted = value.dropLast(1).reversed().mapIndexed { i, c ->
            (c - '0') * if (i % 2 == 0) 3 else 1
        }.sum()
        return (weighted + (value.last() - '0')) % 10 == 0
    }

    fun addProduct(s: State, product: Product): State {
        require(product.id !in s.products && (product.gtin == null || s.products.values.none { it.gtin == product.gtin }))
        return s.copy(revision = s.revision + 1, products = s.products + (product.id to product))
    }
    fun addPack(s: State, pack: Pack): State {
        require(pack.id !in s.packs && pack.productId in s.products)
        return s.copy(revision = s.revision + 1, packs = s.packs + (pack.id to PackEntry(pack, PackStatus.SEALED)))
    }
    fun setMachine(s: State, id: String, calibration: String): State {
        require(id.isNotBlank() && calibration.isNotBlank())
        val old = s.machines[id] ?: Machine(calibration)
        return s.copy(revision = s.revision + 1, machines = s.machines + (id to old.copy(calibration = calibration)))
    }
    fun setIntent(s: State, key: ProfileDrink, intent: Intent): State {
        require(key.profile.isNotBlank() && key.drink.isNotBlank())
        return s.copy(revision = s.revision + 1, intents = s.intents + (key to intent))
    }

    /** Finish/open in one immutable transition; no active bean is attached to a profile. */
    fun transition(
        s: State, revision: Long, machine: String, previous: String?, next: String?,
        at: Long, hopper: Association = Association.UNKNOWN,
    ): State {
        val m = requireNotNull(s.machines[machine])
        require(s.revision == revision && previous == m.activePack && previous != next && at > 0)
        var packs = s.packs
        if (previous != null) {
            val p = packs.getValue(previous)
            require(p.status == PackStatus.ACTIVE && at >= requireNotNull(p.openedAt))
            packs = packs + (previous to p.copy(status = PackStatus.FINISHED, closedAt = at))
        }
        if (next != null) {
            val p = packs.getValue(next)
            require(p.status == PackStatus.SEALED)
            packs = packs + (next to p.copy(status = PackStatus.ACTIVE, openedAt = at))
        } else require(hopper != Association.EXACT)
        return s.copy(revision = s.revision + 1, packs = packs,
            machines = s.machines + (machine to m.copy(activePack = next, hopper = hopper)))
    }

    fun refill(s: State, revision: Long, machine: String, pack: String, hopper: Association): State {
        val m = requireNotNull(s.machines[machine])
        require(s.revision == revision && m.activePack == pack && s.packs[pack]?.status == PackStatus.ACTIVE)
        return s.copy(revision = s.revision + 1, machines = s.machines + (machine to m.copy(hopper = hopper)))
    }

    fun record(s: State, o: Observation): State {
        val machine = requireNotNull(s.machines[o.machine])
        require(listOf(o.id, o.profile, o.drink, o.recipeVersion).all { it.isNotBlank() } && o.at > 0)
        require(s.history.none { it.id == o.id } && o.calibration == machine.calibration)
        require(o.rating == null || o.rating in 1..5)
        require(o.packId == null || (o.packId == machine.activePack && o.at >= requireNotNull(s.packs[o.packId]?.openedAt)))
        if (o.association == Association.EXACT) require(o.packId != null && machine.hopper == Association.EXACT)
        require(o.origin != Origin.SIMULATED || !o.recipeConfirmed)
        return s.copy(revision = s.revision + 1, history = s.history + o.copy(tasteTags = o.tasteTags.toSet()))
    }

    private fun product(s: State, o: Observation): String? =
        if (o.association == Association.EXACT) s.packs[o.packId]?.pack?.productId else null

    /** Exact confirmed history, newest first; no cross-profile or cross-calibration fallback. */
    fun confirmed(s: State, profile: String, drink: String, machine: String, product: String): List<Observation> {
        val calibration = s.machines[machine]?.calibration ?: return emptyList()
        return s.history.filter {
            it.profile == profile && it.drink == drink && it.machine == machine &&
                it.calibration == calibration && it.origin != Origin.SIMULATED && it.recipeConfirmed &&
                product(s, it) == product
        }.sortedWith(compareByDescending<Observation> { it.at }.thenBy { it.id })
    }

    fun favorites(s: State, profile: String, dimension: Dimension): List<Score> {
        val scores = s.history.asSequence().filter {
            it.profile == profile && it.origin != Origin.SIMULATED && it.rating != null
        }.mapNotNull { o ->
            val p = product(s, o)
            val key = when (dimension) {
                Dimension.PRODUCT -> if (p == null) null else Key(product = p)
                Dimension.DRINK -> Key(drink = o.drink)
                Dimension.PRODUCT_DRINK -> if (p == null) null else Key(p, o.drink)
            }
            key?.let { it to requireNotNull(o.rating) }
        }.groupBy({ it.first }, { it.second }).map { (key, ratings) ->
            Score(key, ratings.sumOf { it.toLong() }, ratings.size)
        }.sortedWith(compareByDescending<Score> { it.mean }.thenBy { it.key.product ?: "" }.thenBy { it.key.drink ?: "" })
        return scores.map { a -> a.copy(tied = scores.any { b ->
            a.key != b.key && a.total * b.samples == b.total * a.samples
        }) }
    }
}
