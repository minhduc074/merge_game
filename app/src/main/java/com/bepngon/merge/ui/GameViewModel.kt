package com.bepngon.merge.ui

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.bepngon.merge.BuildConfig
import com.bepngon.merge.data.SaveManager
import com.bepngon.merge.data.remote.BackendRepository
import com.bepngon.merge.data.remote.GameConfigPayloadDto
import com.bepngon.merge.data.remote.LeaderboardResponse
import com.bepngon.merge.data.remote.PlayerDto
import com.bepngon.merge.game.DecorEngine
import com.bepngon.merge.game.GameEngine
import com.bepngon.merge.game.GameEvent
import com.bepngon.merge.game.GameState
import com.bepngon.merge.game.BoardItem
import com.bepngon.merge.game.GameBalance
import com.bepngon.merge.game.GeneratorTuning
import com.bepngon.merge.game.ItemCatalog
import com.bepngon.merge.game.OrderTierRule
import com.bepngon.merge.game.SpawnEntry
import com.bepngon.merge.game.ItemSource
import com.bepngon.merge.game.RoomSave
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asSharedFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

private const val ORDER_TICK_MS = 1_000L

data class GameUiState(
    val game: GameState,
    val loading: Boolean = true,
    val showRestartConfirm: Boolean = false,
    val showBag: Boolean = false,
    val showAchievements: Boolean = false,
    val showDaily: Boolean = false,
    val showGuide: Boolean = false,
    val showMiniGame: Boolean = false,
    val showBlockGame: Boolean = false,
    val showDecor: Boolean = false,
    val showLeaderboard: Boolean = false,
    val decorUndoDepth: Int = 0,
    val decorRedoDepth: Int = 0,
    val nowMs: Long = 0,
) {
    val showOnboarding: Boolean get() = !loading && !game.onboardingDone
}

class GameViewModel(app: Application) : AndroidViewModel(app) {

    private val saveManager = SaveManager(app)
    private val backend = BackendRepository(app)
    private val lastSubmittedScores = mutableMapOf<String, Int>()
    private val lastScoreSubmitAtMs = mutableMapOf<String, Long>()
    private val pendingScoreSubmissions = mutableMapOf<String, Int>()
    private var scoreFlushRunning = false
    private var scoreFlushQueued = false
    private var startedAtMs = 0L
    private var activeConfigVersion = 0

    private val _ui = MutableStateFlow(GameUiState(game = GameEngine.initialState()))
    val ui: StateFlow<GameUiState> = _ui.asStateFlow()

    private val _events = MutableSharedFlow<GameEvent>(extraBufferCapacity = 32)
    val events: SharedFlow<GameEvent> = _events.asSharedFlow()

    init {
        startedAtMs = System.currentTimeMillis()
        track("app_open")
        viewModelScope.launch {
            runCatching { backend.ensurePlayer() }
                .onSuccess { submitCurrentScores() }
        }
        viewModelScope.launch {
            saveManager.load(nowMs())?.let { restored ->
                _ui.value = _ui.value.copy(game = restored)
                submitCurrentScores()
            }
            _ui.value = _ui.value.copy(loading = false)
            backend.cachedGameConfig()?.let { (version, payload) -> applyRemoteConfig(version, payload, cached = true) }
            val fetched = runCatching { backend.fetchGameConfig() }.getOrNull()
            if (fetched != null) {
                applyRemoteConfig(fetched.first, fetched.second, cached = false)
            } else if (activeConfigVersion == 0) {
                track("config_fallback")
            }
        }
        viewModelScope.launch {
            while (true) {
                delay(60_000L)
                runCatching { backend.fetchGameConfig() }.getOrNull()?.let { (version, payload) -> applyRemoteConfig(version, payload, cached = false) }
            }
        }
        viewModelScope.launch {
            while (true) {
                delay(20_000L)
                runCatching { backend.flushAnalytics() }
            }
        }
        viewModelScope.launch {
            while (true) {
                delay(ORDER_TICK_MS)
                applyEngine { GameEngine.tick(it, nowMs()) }
                _ui.value = _ui.value.copy(nowMs = nowMs())
            }
        }
    }


    private fun applyRemoteConfig(version: Int, payload: GameConfigPayloadDto, cached: Boolean) {
        activeConfigVersion = version
        applyGameConfig(payload)
        track("config_loaded", buildJsonObject {
            put("version", version)
            put("cached", cached)
        })
    }

    private fun track(eventName: String, payload: JsonObject? = null) {
        viewModelScope.launch {
            runCatching { backend.trackAnalytics(eventName, payload, activeConfigVersion) }
        }
    }

    private fun trackGameEvent(event: GameEvent) {
        when (event) {
            is GameEvent.Spawned -> track("generator_tapped", buildJsonObject {
                put("cellIndex", event.cellIndex)
                put("defId", event.item.defId)
            })
            is GameEvent.OrderSpawned -> track("order_spawned", buildJsonObject {
                put("orderId", event.order.id)
                put("customer", event.order.customer.name)
                put("items", event.order.required.size)
            })
            is GameEvent.OrderCompleted -> track("order_completed", buildJsonObject {
                put("orderId", event.order.id)
                put("coins", event.coinsGained)
                put("xp", event.xpGained)
            })
            is GameEvent.LevelUp -> track("level_up", buildJsonObject { put("level", event.level) })
            is GameEvent.OnboardingFinished -> track("onboarding_finished")
            is GameEvent.MiniGameFinished -> track("mini_finished", buildJsonObject {
                put("score", event.score)
                put("energy", event.energy)
            })
            is GameEvent.BlockGameFinished -> track("block_finished", buildJsonObject {
                put("score", event.score)
                put("energy", event.energy)
            })
            else -> Unit
        }
    }

    /** Apply server-published generator tuning. Full generators are topped up when
     *  maxCharges increases; over-cap charges are clamped when it decreases. */
    private fun applyGameConfig(payload: GameConfigPayloadDto) {
        val tunings = payload.generators.mapValues { (_, gen) ->
            GeneratorTuning(
                maxCharges = gen.maxCharges,
                spawnTable = gen.spawnTable.map { SpawnEntry(it.itemId, it.weight) },
            )
        }
        val oldMaxes = tunings.keys.associateWith { ItemCatalog[it].maxCharges }
        if (tunings.isNotEmpty()) ItemCatalog.applyGeneratorTunings(tunings)
        val newMaxes = tunings.keys.associateWith { ItemCatalog[it].maxCharges }
        payload.energy?.let {
            GameBalance.energyCap = it.cap
            GameBalance.energyPerSpawn = it.perSpawn
            GameBalance.energyRegenMs = it.regenMs
        }
        payload.generatorTiming?.let {
            GameBalance.genCooldownMs = it.cooldownMs
            GameBalance.genRegenMs = it.regenMs
        }
        payload.orders?.let {
            GameBalance.orderIntervalMinMs = it.intervalMinMs
            GameBalance.orderIntervalMaxMs = it.intervalMaxMs
            GameBalance.maxActiveOrders = it.maxActive
            GameBalance.orderTierWindow = it.tierWindow
            GameBalance.orderTierLevelSpan = it.tierLevelSpan
            GameBalance.rareOrderWeight = it.rareWeight
            GameBalance.orderTierTables = it.tierTables.mapValues { (_, rows) ->
                rows.map { row -> OrderTierRule(row.fromLevel, row.minTier, row.maxTier) }
                    .sortedBy(OrderTierRule::fromLevel)
            }
            GameBalance.orderCountWeightOne = it.countWeights.one
            GameBalance.orderCountWeightTwo = it.countWeights.two
            GameBalance.orderCountWeightThree = it.countWeights.three
        }
        payload.xp?.let {
            GameBalance.xpBase = it.base
            GameBalance.xpLinear = it.linear
            GameBalance.xpQuadratic = it.quadratic
        }
        payload.rewards?.let {
            GameBalance.comboWindowMs = it.comboWindowMs
            GameBalance.comboMin = it.comboMin
            GameBalance.qteEnergy = it.qteEnergy
            GameBalance.qteCoins = it.qteCoins
            GameBalance.miniEnergyBrackets = it.miniEnergyBrackets.mapNotNull { row -> row.getOrNull(0)?.let { a -> row.getOrNull(1)?.let { b -> a to b } } }
            GameBalance.blockEnergyBrackets = it.blockEnergyBrackets.mapNotNull { row -> row.getOrNull(0)?.let { a -> row.getOrNull(1)?.let { b -> a to b } } }
        }
        applyEngine { state ->
            var changed = false
            fun retune(item: BoardItem?): BoardItem? {
                if (item == null || item.charges < 0) return item
                val newMax = newMaxes[item.defId] ?: return item
                val oldMax = oldMaxes[item.defId] ?: newMax
                val charges = when {
                    item.charges > newMax -> newMax
                    item.charges >= oldMax && newMax > oldMax -> newMax
                    else -> item.charges
                }
                if (charges == item.charges) return item
                changed = true
                return item.copy(charges = charges)
            }
            val cells = state.cells.map(::retune)
            val inventory = state.inventory.map(::retune)
            if (!changed) return@applyEngine state to emptyList()
            state.copy(cells = cells, inventory = inventory) to emptyList()
        }
        _ui.value = _ui.value.copy(nowMs = nowMs())
    }

    fun moveOrMerge(from: Int, to: Int) = applyEngine { GameEngine.moveOrMerge(it, from, to) }

    fun inventoryToBoard(slot: Int, to: Int) =
        applyEngine { GameEngine.inventoryToBoard(it, slot, to) }

    fun boardToInventory(from: Int, slot: Int) =
        applyEngine { GameEngine.boardToInventory(it, from, slot) }

    fun moveInInventory(from: Int, to: Int) =
        applyEngine { GameEngine.moveInInventory(it, from, to) }

    fun tapGenerator(cellIndex: Int) = applyEngine { GameEngine.tapGenerator(it, cellIndex, nowMs()) }

    fun buyInventorySlot() = applyEngine { GameEngine.buyInventorySlot(it) }

    fun retrieveToBoard(slot: Int) = applyEngine { GameEngine.retrieveToBoard(it, slot) }

    fun openBag() {
        _ui.value = _ui.value.copy(showBag = true)
    }

    fun closeBag() {
        _ui.value = _ui.value.copy(showBag = false)
    }

    fun openAchievements() {
        _ui.value = _ui.value.copy(showAchievements = true)
    }

    fun closeAchievements() {
        _ui.value = _ui.value.copy(showAchievements = false)
    }

    fun openLeaderboard() {
        _ui.value = _ui.value.copy(showLeaderboard = true)
        track("leaderboard_viewed")
        submitCurrentScores(force = true)
    }

    fun closeLeaderboard() {
        _ui.value = _ui.value.copy(showLeaderboard = false)
    }

    suspend fun loadLeaderboard(board: String): LeaderboardResponse = backend.leaderboard(board)

    suspend fun loadLeaderboardAroundMe(board: String): LeaderboardResponse = backend.aroundMe(board)

    suspend fun updateNickname(nickname: String): PlayerDto = backend.updateNickname(nickname)

    suspend fun playerIdentity() = backend.ensurePlayer()

    fun openDaily() {
        _ui.value = _ui.value.copy(showDaily = true)
    }

    fun closeDaily() {
        _ui.value = _ui.value.copy(showDaily = false)
    }

    fun openGuide() {
        _ui.value = _ui.value.copy(showGuide = true)
    }

    fun closeGuide() {
        _ui.value = _ui.value.copy(showGuide = false)
    }

    fun claimAchievement(id: String) =
        applyEngine { GameEngine.claimAchievement(it, id) }

    fun claimDaily() =
        applyEngine { GameEngine.claimDaily(it, System.currentTimeMillis()) }

    fun dailyReady(): Boolean =
        GameEngine.dailyReady(_ui.value.game, System.currentTimeMillis())

    fun finishOnboarding() = applyEngine { GameEngine.finishOnboarding(it) }

    fun deliverToOrder(orderId: Long, source: ItemSource, index: Int) =
        applyEngine { GameEngine.deliverToOrder(it, orderId, source, index, nowMs()) }

    fun autoFulfillOrder(orderId: Long) =
        applyEngine { GameEngine.autoFulfillOrder(it, orderId, nowMs()) }

    fun claimQte() = applyEngine { GameEngine.claimQte(it, nowMs()) }



    fun upgradeGenerator(uid: Long) = applyEngine { GameEngine.upgradeGenerator(it, uid) }

    fun openMiniGame() {
        // plays are unlimited — just show the game
        _ui.value = _ui.value.copy(showMiniGame = true)
    }

    fun finishMiniGame(score: Int) {
        applyEngine { GameEngine.finishMiniGame(it, score, nowMs()) }
        submitScoreAsync("mini", score, force = true)
        _ui.value = _ui.value.copy(showMiniGame = false)
    }

    fun closeMiniGame() {
        _ui.value = _ui.value.copy(showMiniGame = false)
    }

    fun openBlockGame() {
        _ui.value = _ui.value.copy(showBlockGame = true)
    }

    fun finishBlockGame(score: Int) {
        applyEngine { GameEngine.finishBlockGame(it, score, nowMs()) }
        submitScoreAsync("block", score, force = true)
        _ui.value = _ui.value.copy(showBlockGame = false)
    }

    fun closeBlockGame() {
        _ui.value = _ui.value.copy(showBlockGame = false)
    }

    // ---------- decor editor ----------

    /** Session-only undo/redo: snapshots of each edited [RoomSave] —
     *  rooms are a few KB, so copying beats inverse commands for safety. */
    private val decorUndo = ArrayDeque<Pair<String, RoomSave>>()
    private val decorRedo = ArrayDeque<Pair<String, RoomSave>>()

    fun openDecor() {
        decorUndo.clear()
        decorRedo.clear()
        syncDecorDepth()
        _ui.value = _ui.value.copy(showDecor = true)
    }

    fun closeDecor() {
        _ui.value = _ui.value.copy(showDecor = false)
    }

    fun decorPlace(roomId: String, itemId: String, variantId: String, gx: Int, gy: Int, rot: Int) =
        decorOp(roomId) { DecorEngine.placeItem(it, roomId, itemId, variantId, gx, gy, rot) }

    fun decorMove(roomId: String, uid: Long, gx: Int, gy: Int, rot: Int) =
        decorOp(roomId) { DecorEngine.movePlaced(it, roomId, uid, gx, gy, rot) }

    fun decorRemove(roomId: String, uid: Long) =
        decorOp(roomId) { DecorEngine.removePlaced(it, roomId, uid) }

    fun decorRotate(roomId: String, uid: Long) =
        decorOp(roomId) { DecorEngine.rotatePlaced(it, roomId, uid) }

    fun decorSetVariant(roomId: String, uid: Long, variantId: String) =
        decorOp(roomId) { DecorEngine.setVariant(it, roomId, uid, variantId) }

    fun decorSetScale(roomId: String, uid: Long, scale: Float) =
        decorOp(roomId) { DecorEngine.setScale(it, roomId, uid, scale) }

    fun decorPaint(roomId: String, variantId: String, wallSide: Int? = null) =
        decorOp(roomId) { DecorEngine.setPaint(it, roomId, variantId, wallSide) }

    fun decorReorder(roomId: String, uid: Long, front: Boolean) =
        decorOp(roomId) { DecorEngine.reorderPlaced(it, roomId, uid, front) }

    fun decorCycleVariant(roomId: String, uid: Long) =
        decorOp(roomId) { DecorEngine.cycleVariant(it, roomId, uid) }

    fun decorAutoPlace(roomId: String, itemId: String, variantId: String) =
        decorOp(roomId) { DecorEngine.placeAuto(it, roomId, itemId, variantId) }

    fun undoDecor() {
        val (roomId, snap) = decorUndo.removeLastOrNull() ?: return
        _ui.value.game.decor.rooms[roomId]?.let { decorRedo.addLast(roomId to it) }
        applyEngine { s ->
            s.copy(
                decor = s.decor.copy(rooms = s.decor.rooms + (roomId to snap)),
            ) to emptyList()
        }
        syncDecorDepth()
    }

    fun redoDecor() {
        val (roomId, snap) = decorRedo.removeLastOrNull() ?: return
        _ui.value.game.decor.rooms[roomId]?.let { decorUndo.addLast(roomId to it) }
        applyEngine { s ->
            s.copy(
                decor = s.decor.copy(rooms = s.decor.rooms + (roomId to snap)),
            ) to emptyList()
        }
        syncDecorDepth()
    }

    private fun decorOp(roomId: String, op: (GameState) -> Pair<GameState, List<GameEvent>>) {
        val before = _ui.value.game.decor.rooms[roomId] ?: return
        applyEngine { s ->
            val (n, ev) = op(s)
            val evs = ev.toMutableList()
            GameEngine.checkAchievements(n, evs) to evs
        }
        val after = _ui.value.game.decor.rooms[roomId]
        if (after !== before) {
            decorUndo.addLast(roomId to before)
            decorRedo.clear()
            if (decorUndo.size > 50) decorUndo.removeFirst()
            syncDecorDepth()
        }
    }

    private fun syncDecorDepth() {
        _ui.value = _ui.value.copy(
            decorUndoDepth = decorUndo.size,
            decorRedoDepth = decorRedo.size,
        )
    }

    /** Debug cheat — coin chip tapped 10×; no-op in release builds. */
    fun debugMaxOut() {
        if (BuildConfig.DEBUG) applyEngine { GameEngine.debugMaxOut(it) }
    }

    fun askRestart() {
        _ui.value = _ui.value.copy(showRestartConfirm = true)
    }

    fun dismissRestart() {
        _ui.value = _ui.value.copy(showRestartConfirm = false)
    }

    fun restart() {
        startedAtMs = System.currentTimeMillis()
        _ui.value = GameUiState(game = GameEngine.initialState(), loading = false)
        viewModelScope.launch { saveManager.clear() }
    }

    private fun nowMs(): Long = System.currentTimeMillis() - startedAtMs

    private fun applyEngine(op: (GameState) -> Pair<GameState, List<GameEvent>>) {
        val current = _ui.value.game
        val (next, events) = op(current)
        if (next === current && events.isEmpty()) return
        _ui.value = _ui.value.copy(game = next)
        events.forEach {
            _events.tryEmit(it)
            trackGameEvent(it)
        }
        if (next !== current) {
            if (next.score != current.score) submitScoreAsync("main", next.score)
            viewModelScope.launch { saveManager.save(next, nowMs()) }
        }
    }

    private fun submitCurrentScores(force: Boolean = false) {
        val game = _ui.value.game
        submitScoreAsync("main", game.score, force)
        if (game.miniBest > 0) submitScoreAsync("mini", game.miniBest, force)
        if (game.blockBest > 0) submitScoreAsync("block", game.blockBest, force)
    }

    private fun submitScoreAsync(board: String, score: Int, force: Boolean = false) {
        if (score <= 0) return
        val now = System.currentTimeMillis()
        val lastScore = lastSubmittedScores[board] ?: -1
        val lastAt = lastScoreSubmitAtMs[board] ?: 0L
        if (!force && (score <= lastScore || now - lastAt < 30_000L)) return
        pendingScoreSubmissions[board] = maxOf(pendingScoreSubmissions[board] ?: 0, score)
        flushPendingScores()
    }

    private fun flushPendingScores() {
        if (scoreFlushRunning) {
            scoreFlushQueued = true
            return
        }
        scoreFlushRunning = true
        viewModelScope.launch {
            try {
                while (pendingScoreSubmissions.isNotEmpty()) {
                    val (board, score) = pendingScoreSubmissions.entries.first()
                    val submitted = runCatching { backend.submitScore(board, score, activeConfigVersion) }.isSuccess
                    if (!submitted) break
                    pendingScoreSubmissions.remove(board)
                    lastSubmittedScores[board] = maxOf(lastSubmittedScores[board] ?: -1, score)
                    lastScoreSubmitAtMs[board] = System.currentTimeMillis()
                }
            } finally {
                scoreFlushRunning = false
                if (scoreFlushQueued) {
                    scoreFlushQueued = false
                    if (pendingScoreSubmissions.isNotEmpty()) flushPendingScores()
                }
            }
        }
    }

}
