# Bếp Ngon Merge

Merge game (kiểu Merge Mansion / Travel Town) cho Android: board 5x7, tap generator để spawn item, kéo 2 item giống nhau để merge lên tier cao hơn, kéo xuống sell zone để bán lấy coins. Theme trái cây + đồ ăn, phong cách cute.

## Stack

- Kotlin + Jetpack Compose (Material3), MVVM
- AGP 8.13.2, Kotlin 2.2.21, Compose BOM 2025.11.01, minSdk 26, target/compileSdk 36
- Save game: DataStore Preferences + kotlinx.serialization (`data/SaveManager.kt`)
- Game logic thuần Kotlin tách riêng trong `game/` (`ItemCatalog`, `GameEngine`, `GameModels`) — có unit test ở `app/src/test/`

## Commands

```sh
./gradlew.bat assembleDebug          # build APK -> app/build/outputs/apk/debug/app-debug.apk
./gradlew.bat assembleRelease        # release signed APK -> app/build/outputs/apk/release/app-release.apk
./gradlew.bat testDebugUnitTest      # chạy unit test engine

cd server && npm run typecheck       # typecheck backend NestJS
cd server && npm test                # backend unit tests
cd server && npm run build           # backend production build
cd server && npm run dev             # chạy API local :3000 (cần server/.env)
```

Release: ký bằng `keystore/bepngon.jks` (gitignored), credentials đọc từ `local.properties`
(`RELEASE_STORE_FILE/RELEASE_STORE_PASSWORD/RELEASE_KEY_ALIAS/RELEASE_KEY_PASSWORD`). Nếu thiếu
keys đó, release build vẫn chạy nhưng APK không được ký (unsigned). minify R8 + shrinkResources bật —
proguard rules giữ kotlinx.serialization serializers.

## Emulator (quan trọng)

- AVD tốt: `merge_dev35` (Android 15, image `system-images;android-35;google_apis_playstore;x86_64`, RAM 4G, 6 cores). **ĐỪNG dùng `merge_dev`** — image android-36.1 bị bug package manager (app install xong nhưng `am start` báo "does not exist") + gfxstream hang boot.
- Launch: `emulator -avd merge_dev35 -gpu angle_indirect -memory 4096 -cores 6`
  - `-gpu host` (gfxstream/NVIDIA) làm guest kẹt ở boot; `-gpu guest` boot được nhưng không render. `angle_indirect` là chạy ngon.
- adb shell path bị Git Bash convert (`/sdcard/x` -> `C:/Program Files/Git/...`) — thêm `MSYS_NO_PATHCONV=1` hoặc dùng `adb exec-out screencap -p > file.png` để chụp màn hình.
- Emulator console screenshot: TCP `127.0.0.1:5554`, `auth <token>` trong `~/.emulator_console_auth_token`, lệnh `screenrecord screenshot <path>`.

## Debug gameplay

- Cheat: bấm badge `Lv.xx` trên TopBar 10 lần → `GameEngine.debugMaxOut` (Lv30, mở hết ô, +99,999🪙,
  full energy/kho/onboarding). Đếm lặng, không hiện UI — đủ 10 tự kích hoạt.
  Chỉ hoạt động trong build DEBUG (`BuildConfig.DEBUG`).
- Minigame thả trái: không giới hạn lượt; thưởng ⚡ lũy tiến GIẢM dần theo mốc điểm,
  không trần (`miniEnergyFor` + `MINI_ENERGY_BRACKETS`: /10 tới 100đ, /25 tới 300đ,
  /40 tới 700đ, /60 trên — 2000đ ≈ 50⚡, 5000đ ≈ 99⚡; `finishMiniGame`).
  Điểm = points của trái mới `(tier+1)²` (4/9/16/…/121), merge 2 dưa hấu +150; chỉ thả được 4 trái nhỏ nhất.
- Minigame xếp khối (Block Blast!): engine thuần `game/BlockBlastEngine.kt` (grid 6×6 `IntArray(36)`,
  16 shape đơn giản trong `BlockBlast` lookup qua `byId` — bar/dot/vuông/chữ nhật/L-tromino, không T/S/Z/V/U/W/plus/sq3;
  tray 3 khối refill khi đặt hết; smart RNG đổi weight theo fill% + phân tích placement
  (fit/setup/line-finisher), pity tăng theo `clearlessMoves`, đảm bảo ≥1 khối đặt được khi bàn nửa chật;
  chỉ clear mới có điểm: line 100/300/600/1200/2500+, combo ×(1+0.5·combo) cap ×2.5, all-clear +3000).
  `placePiece` trả `BlastPlacement` (đã rename khỏi `Placement`
  vì trùng enum của DecorModels) kèm `clearedCells: Map<idx, delayMs>` cho wave nổ. UI
  `ui/components/BlockBlastGame.kt` — mở từ nút thứ 2 "🧱 Chơi Xếp khối" trong energy StatInfoCard.
  Thưởng `blockEnergyFor` + `BLOCK_ENERGY_BRACKETS` qua `finishBlockGame`; `GameState.blockBest`,
  `Metric.BLOCK_BEST` + block achievements, event `BlockGameFinished`. Test `BlockBlastEngineTest.kt`.
  - Drag coords: `dragPos`/`boardBounds`/`slotRects` đều theo `boundsInRoot()` (gốc window) nhưng
    `.offset` của khối đang kéo là parent-local — phải trừ `rootBounds.topLeft` (GameScreen root có
    `statusBarsPadding` nên Box game không ở (0,0) → sai ~statusBarHeight nếu quên). Lift đo từ
    ĐÁY khối (`dragPos.y - lift - hPx`), không phải tâm — khối cao mới không đè ngón tay.
  - `SoundManager.play(sfx, rate)` + `playMergePitch(combo)` = pitch theo combo.

### Quy trình sau mỗi lần sửa (user yêu cầu)

1. `./gradlew.bat :app:assembleDebug` → `adb install -r app/build/outputs/apk/debug/app-debug.apk`
2. `adb shell monkey -p com.bepngon.merge -c android.intent.category.LAUNCHER 1` → `adb exec-out screencap -p > shot.png` để verify bằng mắt.
3. Hiệu ứng khó trigger (combo x3, lên cấp...) → tạm patch điều kiện hiển thị, chụp màn hình, rồi revert + build lại bản sạch trước khi báo xong.
4. Xoá file screenshot/preview tạm sau khi verify xong.
5. Sau mỗi lần fix xong + verify OK thì commit luôn (user yêu cầu).

### adb

```sh
adb shell input tap <x> <y>              # tap generator
adb shell input swipe x1 y1 x2 y2 1500   # kéo item merge/bán
adb exec-out screencap -p > shot.png     # chụp màn hình
```

## Decor editor

- `game/DecorModels.kt` + `DecorCatalog.kt` (DSL giống ItemCatalog: thêm đồ = 1 `item()` + `V()` variants) + `DecorEngine.kt` (pure, mọi op đi qua `GameState.decor`) — test `DecorEngineTest.kt`.
- Mở từ chip "🛋️ Trang trí" trong `RoomScreen` → flag `showDecor` → `ui/components/DecorScreen.kt`.
- Phòng = grid `RoomDef.cols`×`rows`, `wallRows` đầu là vùng treo tường (WALL item). Va chạy chỉ trong cùng `DecorLayer` → thảm nằm dưới bàn OK. Paint = `Placement.PAINT`, mua là phủ cả mặt (`wallPaint`/`floorPaint`, màu = `variant.tint`).
- **View isometric** (kiểu góc phòng 2 tường + sàn hình thoi): `IsoMap` trong DecorScreen ánh xạ grid ↔ toạ độ theo landmarks (fractions trong `Iso` object, đo tay từ ảnh gốc). Sàn: gx theo trục `ex` (xuống-phải), hàng gy−wallRows theo `ey` (xuống-trái). Tường: `rot` mã hoá phía — `rot=0` = tường phải (+x), `rot=90` = tường trái (+y); gx = ô dọc tường, gy = hàng theo chiều cao. `snapToCell` trả (gx,gy,rot) — đồ tường tự chọn phía theo con trỏ. `canPlace` skip overlap khi khác phía tường.
- Variant `priceCoins = 0` = starter (luôn dùng được); còn lại vào `ownedVariants` khi mua — `placeItem`/`setVariant`/`setPaint` mua+áp dụng atomic (trừ coin 1 lần).
- Art = sprite `decor_<itemId>.png` trong drawable-nodpi render qua `DecorArt` (DecorScreen) + recolor variant bằng `ColorFilter.tint(tint, BlendMode.Modulate)` (API-safe minSdk 26 — `BlendMode.Color` cần API 29); fallback emoji khi thiếu PNG.
- "Xoay" có 2 nghĩa theo `DecorItem.topDown`: item nhìn từ trên (thảm) → xoay bitmap 90° + đổi footprint; item oblique (nội thất) → lật ngang `flip` (sprite nghiêng xoay 90° nhìn rất kì). `footprint()` bỏ qua `rot` cho item không topDown.
- Nền phòng = `RoomShell` **procedural** (Canvas): trời vẽ gradient + mây/trăng/sao (`drawSky`, type lấy từ `tex` của item trời), tường/sàn = fill tint + tile pattern `wtex_*`/`ftex_*` (line-art trong suốt, `tools/gen_patterns.py`) clip theo quad + wainscot band khi `DecorItem.panel`, viền nâu + váy độ dày sàn. Variant paint quyết định cả pattern (qua `item.tex`) lẫn màu — `DecorItem.tex`/`panel` chỉ dùng cho `Placement.PAINT`. Tab "Phòng" = `RoomStyleTray`: pattern tile + hàng chấm màu của pattern đang dùng (đổi pattern giữ suffix màu). `paint_wall`/`paint_floor` cũ giữ ở category `legacy` (không hiện tray) để save cũ resolve được — render ra tường/sàn trơn đúng như trước.
- Undo/redo = snapshot `RoomSave` trong `GameViewModel` (session-only, 50 bước; undo KHÔNG hoàn coin đã mua variant — ownership giữ lại).
- Save trong `SaveData.decor`; `RoomSave.version` riêng để migrate (version lạ → reset phòng đó về trống).
- Phase sau chưa có: surface decor trên bàn (`hostUid`), brief/rating thưởng, sell, camera zoom/pan, room thứ 2.

## Code conventions

- Merge chains định nghĩa trong `game/ItemCatalog.kt` (`chain()` + `generator()` helpers) — thêm family mới = thêm 1 chain + 1 generator chain, không sửa engine. Chuỗi `rare_*` (3 tiers) tự động gắn `isRare` — gen spawn với weight 2, orders hỏi với `GameBalance.rareOrderWeight + level/8` và tier đi theo `orderTierWindow` như chain thường (collapse dần về t3 vì chain ngắn).
- **Spawn table convention**: tier 1 luôn weight cao nhất ở mọi gen tier; mọi bảng tổng = 100. **Gen tier N chỉ spawn item tier 1..N+1** — tier cao hơn merge-only. Chain dài (fruit 11t, bakery 10t) dùng full cap: gen_1 `76/22`, gen_2 `58/27/13`, gen_3 `50/26/14/8`. Chain ngắn (drink 8t, viet 7t) cap thấp hơn 1 tier: gen_1 `76/22`, gen_2 `64/34` (vẫn t1-2 nhưng nhiều t2 hơn), gen_3 `52/30/16` (max t3). + rare 2 ở mọi gen.
- **Analytics client**: `BackendRepository.trackAnalytics` queue persist trong DataStore (cap 500), flush batch tối đa 50 mỗi 20s trong `GameViewModel`; events có sessionId/appVersion/configVersion/clientAt. Hook chính trong `trackGameEvent`.
- **Remote config generators**: `GET api/v1/config/current` được fetch lúc mở app + poll 60s trong `GameViewModel`; cache trong DataStore. App apply `generators.*` qua `ItemCatalog.applyGeneratorTunings` + energy/generatorTiming/orders/xp/rewards qua `game/GameBalance.kt` (schema 1..2, respect `minAppVersionCode`), top-up gen đang full khi max tăng/clamp khi max giảm. `orders.tierTables` là override optional theo family (`fruit/bakery/drink/viet/rare` — rare gom chung), mỗi row `{fromLevel,minTier,maxTier}` áp dụng từ mốc level đó trở đi; thiếu row/family thì fallback formula `tierWindow/tierLevelSpan`. Admin `/admin` tab Config → Orders có editor + preview cho bảng này; app hỗ trợ từ versionCode 6, config cần bắt buộc behavior mới thì set `minAppVersionCode=6`.
- **Generator hồi lượt** (`GameEngine.tapGenerator`/`tick`): `maxCharges = 8 * tier` trong `generator()`; hết sạch (0 lượt) → `cooldownUntilMs` = `GEN_COOLDOWN_MS` (30s) → về full như cũ; còn dư → `rechargeAtMs` hồi +1 lượt mỗi `GEN_REGEN_MS` (30s, catch-up nhiều interval trong `tick`, gen save cũ tự arm timer). `rechargeAtMs` persist qua `rechargeInMs` trong `CellData`. Info card hiện "+1 sau Xs".
- **Energy hồi offline**: `GameState.nextEnergyAtMs` chạy trong `GameEngine.tick` (`applyEnergyRegen`, mặc định +1 mỗi 20s, cap tự nhiên `ENERGY_CAP`, reward vẫn overflow). `SaveManager` persist `energyRegenInMs` + `savedAtEpochMs`; lúc load trừ thời gian app đóng rồi catch-up nhiều interval. Không hồi offline cho các timer khác — chúng vẫn freeze qua `*InMs`.
- `GameEngine` là pure functions: `(GameState, args) -> Pair<GameState, List<GameEvent>>`; UI animate dựa trên `GameEvent` qua SharedFlow.
- **Achievements**: `GameModels.Achievements` — 46 cái, 15 `CHAINS` (claim bậc N → lộ bậc N+1). Metric = state-derived (score/inventoryCap/dailyStreak/miniBest/decor placed/gen tier≥2) + counters `Stats` (merges/ordersDone/coinsEarned/maxTier + spawns/raresFound/qteClaimed/maxCombo — thêm counter = thêm field `Stats` + `StatsData` + chỗ increment). `checkAchievements` là PUBLIC — phải gọi ở MỌI path đổi metric (tap gen, claim QTE/daily, minigame, mua ô kho, nâng gen, wand-dup, decorOp trong VM) để unlock pop ngay.
- Order XP = `tier*1 + 3` mỗi đơn, combo bonus `2*combo` (đã giảm ~1/2 từ `tier*2 + 5` / `4*combo`).
- Callbacks truyền vào `pointerInput` phải đi qua `rememberUpdatedState` — pointerInput coroutine capture lambda cũ, không tự refresh.
- UI đọc `var` thường của engine (`SubakEngine.score`/`nextFruitIndex`...) KHÔNG tự recompose → phải đọc `tick` trong CÙNG lambda innermost chứa dòng đọc đó (lambda memoization skip cả scope cha — đặt `tick` ở cha không đủ). Ví dụ: `tick` trong pill NEXT/Column SCORE của `FruitDropGame`.
- Tọa độ drag/drop tính trong window coords qua `boundsInWindow()` của từng cell. `PointerInputChange.position` trong `detectDragGestures.onDrag` là LOCAL coords của tile — phải cộng `bounds.topLeft` trước khi hit-test.
- Orders/XP/inventory sống trong `GameEngine` (order spawn theo timer trong ViewModel, reward level-up map ở `rewardForLevel`). Drag phân biệt nguồn bằng `ItemSource` (BOARD/INVENTORY) trong `DragState`.

## Art assets

- Art thật nằm trong `app/src/main/res/drawable-nodpi/`, tên file = `defId` (`fruit_4.png`, `gen_bakery_2.png`), customer = `cust_<id>`, icon/UI = `icon_*`/`ui_*`/`fx_*`.
- Render qua `ui/components/GameArt.kt` — lookup drawable theo tên (cache `getIdentifier`), fallback emoji nếu thiếu file. Muốn đổi art cho item chỉ cần thay PNG cùng tên.
- Decor editor: backdrop vườn của sky `"garden"` = `bg_garden.png` (cover-fit toàn canvas, phòng iso vẽ đè lên — giữ vùng giữa ảnh thoáng). Thiếu file thì fallback cảnh vẽ code `drawGarden`. Texture tường/sàn = `wtex_*`/`ftex_*`.
- **Board item/generator art (bản hiện tại)** = Gemini web trong Edge qua `python -u tools/gen_items_browser.py` (cập nhật `HWND` cửa sổ "Google Gemini"; Edge maximize 1920×1080, Gemini ở mode "Hình ảnh"). Generator gen RIÊNG 1 ảnh/prompt ở tỉ lệ 1:1 (`'gen_*'`); item gen 12 cái/ảnh, grid 4×3 ở tỉ lệ 4:3 (`--sheets`, map sheet→ids = `SHEETS` trong `tools/process_items.py`). Generator và item phải ở 2 chat KHÁC nhau, không thì kiểu bệ đế bị lây qua item. Raw → `art_out/items_raw/` (gitignored) → `python tools/process_items.py --sheet` (soft matte color-to-alpha giữ glow, cắt sheet snap theo dòng trống, 256px, + contact sheet `art_out/items_sheet.png`). Luật phân biệt: generator đứng trên bệ tròn màu family (fruit đỏ / bakery cam vàng / drink cyan / viet xanh ngọc), item không bao giờ có bệ; rare = aura vàng + sparkle, và tile rare trên board có nền vàng + viền `Gold` (`GameScreen` BoardCell).
- Download Gemini: click ảnh → viewer full-screen → nút ⬇ (1697,111) (~12s) → back arrow (50,111) (Esc KHÔNG đóng viewer).
- Source sheet gốc (AI gen, 1696×2528): `art_out/Gemini_Generated_Image_*.png`. Script cắt: `python tools/slice_sheet.py` → `art_out/slices/` (gitignored, đã copy vào drawable-nodpi). Prompt pack: `art-prompts.md`.
- Minigame "Thả trái": physics = jbox2d (`game/SubakEngine.kt`, thuần JVM → unit test ở `SubakEngineTest.kt`), art = `subak_*.png` render từ SVG (resvg, convert hsl()→hex trước khi rasterize).
- Minigame "Xếp khối": backdrop `bg_blockblast.png` (navy + jelly mờ, cover-fit dưới cùng, thiếu thì nền navy phẳng). Bản hiện tại gen procedural bằng PIL; regen qua Gemini web = `python -u tools/gen_blockblast_bg.py` (nhớ cập nhật `HWND` của cửa sổ Edge Gemini hiện tại — đổi mỗi lần mở lại Edge). Khối gạch vẽ procedural trong Canvas (jelly bevel + gloss), không cần sprite.
- Slicer: band y-range hardcode theo layout sheet (divider line full-width làm row-projection merge), cột dùng gap detection hoặc even-split snap về cột ít pixel nhất, nền trắng xóa bằng flood-fill từ mép (giữ trắng nội bộ như chai sữa).
- Decor sprites (`decor_*.png`): gen 1 item/prompt qua Gemini web trong Edge — `python -u tools/gen_decor_browser.py` (UI automation: paste prompt → chờ ảnh → click ảnh mở Edge image viewer → ⬇ full-size ≈ 50s → `~/Downloads`), rồi `python tools/process_decor.py` (nền trắng→alpha, trim, 512px). Raw gốc: `art_out/decor_raw/` (gitignored). Lưu ý: OpenRouter key trong `.env` hết hạn → gen_art.py (API) không chạy được; download lag 1 nhịp nếu detect trượt → luôn check contact sheet sau batch.
- Bộ sprite furniture cung cấp sẵn (5 sheet JPG/PNG: `furniture_1`, `furniture_2_walls`, `things_1`, `things_2_people`, `people` — gốc ở `art_out/furniture_pack/`): `python tools/slice_furniture.py` → `art_out/furniture_pack/slices/` (366 sprite, flood-fill nền kem + connected components; gitignored). Map slice→catalog id trong `tools/import_furniture.py` (dict `MAP`) rồi chạy để copy vào drawable-nodpi. Thêm đồ mới = thêm `item()` trong DecorCatalog + 1 dòng MAP.
