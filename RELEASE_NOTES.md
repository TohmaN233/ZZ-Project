# V1.0.2 — High AI and match resolution

## 简体中文

- 更新高难度 AI 的连招模型，改进致命攻击、灵动应对和效果目标选择。AI 建议同步使用新版 High。
- 修正模拟对局中部分卡牌的手牌减费和效果归属判断。
- 玩家 HP 降至 0 后立即结束对局，保留最后一击的伤害表现，跳过变身等后续效果。
- 联机双方与自建服务器请使用相同版本。

## 日本語

- 高難度 AI とアドバイスに新しいコンボモデルを採用し、勝負を決める攻撃、フラッシュの対応、効果の対象選択を改善しました。
- シミュレーション中の一部の手札コスト軽減と効果の適用先を修正しました。
- プレイヤーのライフが 0 になると、最後のダメージを表示して対戦が終了します。変身などの後続効果は発動しません。
- 対戦する両プレイヤーと自前のサーバーのバージョンを揃えてください。

## English

- High AI and advice use the updated combo model for lethal attacks, Flash responses and target selection.
- Fixed how simulations apply certain hand discounts and identify the player affected by an ability.
- The final hit now ends the match at zero player HP before any subsequent transformation or other damage trigger.
- Both players and self-hosted servers should use the same version.

# V1.0.1 — Battle prompts, voices and featured decks

## 简体中文

- 修复移动到 Base、同名多段效果与进化提示串段的问题。敷鹤可以识别移动到费用区的 BS 随从，相关种族判定也已修正。
- 调整卡垫显示范围。拉维尔按服装区分男女声，补充灵动、放置和胜负语音。客户端共收录 423 条语音。
- 精选卡组增至 12 套，新增纯紫 BS，更新白、红、蓝召唤兽构筑，保留原有 8 套基础卡组。
- 联机双方及自建服务器请一同升级到 v1.0.1。

## 日本語

- ベース移動時や進化時に別の効果が表示される問題を修正しました。シキツルはベースに移動した BS ミニオンもマナとして認識します。
- プレイマットの表示範囲を調整しました。衣装に応じた男女ボイスの切り替えと、フラッシュ、配置、勝敗のボイスを追加しました。全423音声を収録しています。
- 紫単 BS を追加し、おすすめデッキは全12種になりました。白・赤・青の召喚獣デッキも更新しました。従来の8デッキは引き続き使えます。
- オンライン対戦では両プレイヤーと自前のサーバーを v1.0.1 に更新してください。

## English

- Fixed incorrect effect prompts for retreats, evolution and cards with multiple abilities sharing a timing. Shikitsuru now counts BS minions moved to the base as mana.
- Adjusted playmat coverage and separated male and female voice lines by outfit. Added Flash, placement, victory and defeat lines for a total of 423 clips.
- Added Mono Purple BS and revised the White, Red and Blue Summoner lists. Choose from 12 featured decks alongside the original 8 decks.
- Both players and self-hosted servers should update to v1.0.1.

# V1.0 — High AI · 3D Codeman · EX04 KAMEN RIDER

## 简体中文

- 高难度 AI 使用新版模型，AI 建议会根据推荐行动播放对应语音。可在「基础设置」中单独调整角色音量。
- 对战界面更新了卡牌和 Force 特效。客户端内置 86 套角色模型及预览和 354 条语音。设置页新增制作人员与致谢。
- 保留 8 套早期卡组，新增 11 套不同主题的精选卡组，可直接对战或复制编辑。
- 新增 EX04 假面骑士 68 张卡及战斗中变身。对应的 EX04 与 EX04C 卡牌合计最多放入三张。
- 组卡时可查看合法环境，在线及局域网房主可按 PC02R、EVOLVE、假面骑士或全部卡牌限制构筑。
- 联机双方和自建服务器请一同升级到 v1.0.0。

## 日本語

- 高難度 AI を更新しました。AI の提案に応じてボイスが流れ、基本設定で音量を調節できます。
- カードとフォースの演出を更新しました。衣装別の 3D モデルとプレビュー 86 セット、ボイス 354 本を同梱し、設定にクレジットを追加しました。
- 従来の 8 デッキに加え、テーマの異なるおすすめデッキ 11 種が登場。対戦に使うほか、コピーして編集できます。
- EX04 仮面ライダー全68枚とバトル中の変身を追加しました。対応する EX04 と EX04C のカードは合計3枚までです。
- デッキ編成で使用可能な環境を確認できます。オンラインと LAN では、ルーム作成時に PC02R、EVOLVE、仮面ライダー、全カードから選べます。
- 両プレイヤーと自前のサーバーを v1.0.0 に更新してください。

## English

- High difficulty uses the new AI model. Advice can now play a voice line for the suggested action. Adjust character volume in Basic Settings.
- Updated card and Force effects. All clients include 86 outfit models with previews and 354 voice clips. Find Credits in Settings.
- Kept the original 8 decks and added 11 distinct featured decks. Play them directly or edit a copy.
- Added all 68 EX04 KAMEN RIDER cards and in-battle transformations. Paired EX04 and EX04C printings share a three-copy limit.
- Check deck legality in the editor. Online and LAN hosts can choose from four cumulative pools ending at PC02R, EVOLVE, KAMEN RIDER or all cards.
- Both players and self-hosted servers should update to v1.0.0.

## Downloads

- [Windows installer](https://github.com/TohmaN233/ZZ-Project/releases/download/v1.0.0/ZZ-Project-v1.0.0-Windows-Setup.exe)
- [Linux portable bundle](https://github.com/TohmaN233/ZZ-Project/releases/download/v1.0.0/ZZ-Project-v1.0.0-Linux.tar.gz)
- [Source package](https://github.com/TohmaN233/ZZ-Project/releases/download/v1.0.0/ZZ-Project-v1.0.0-source.zip)
- [Self-hosted multiplayer server](https://github.com/TohmaN233/ZZ-Project/releases/download/v1.0.0/ZZ-Multiplayer-v1.0.0.tar.gz)
- [SHA256 checksums](https://github.com/TohmaN233/ZZ-Project/releases/download/v1.0.0/SHA256SUMS.txt)

# v0.8.4 - Mac Support

## 简体中文

支持 Mac。

## 日本語

Mac に対応しました。

## English

Added Mac support.

## Downloads

- [Windows installer](https://github.com/TohmaN233/ZZ-Project/releases/download/v0.8.4/ZZ-Project-v0.8.4-Windows-Setup.exe)
- [Linux portable bundle](https://github.com/TohmaN233/ZZ-Project/releases/download/v0.8.4/ZZ-Project-v0.8.4-Linux.tar.gz)
- [Source package](https://github.com/TohmaN233/ZZ-Project/releases/download/v0.8.4/ZZ-Project-v0.8.4-source.zip)
- [Self-hosted multiplayer server](https://github.com/TohmaN233/ZZ-Project/releases/download/v0.8.4/ZZ-Multiplayer-v0.8.4.tar.gz)
- [SHA256 checksums](https://github.com/TohmaN233/ZZ-Project/releases/download/v0.8.4/SHA256SUMS.txt)

# v0.8.3 - Duel Modes and Responsive Layout

## 简体中文

- **模式入口调整**：游戏大厅现直接开放上帝视角（`god`，用于自己测试左手打右手）和 `AI vs AI` 模式，不再受开发者模式开关限制。`DEBUG` 调试面板与 `/api/debug/*` 接口仍保留在开发者模式内。
- **窗口自适应修复**：消除桌面端 `981px~1075px` 宽及 `< 760px` 高时的裁切问题，优化窄高窗口下的顶栏、棋盘、手牌、Force 槽位与弃牌/卡组布局，并补齐大厅启动条 `<= 1120px` 及卡组编辑器 `<= 980px` 的换行/单列适配。
- 本次更新不改变卡牌规则和 AI 模型权重。联机双方和服务器需使用 v0.8.3。

## 日本語

- **対戦モードの開放**：ゲームロビーで神視点（`god`、一人二役のテスト用）と `AI vs AI` を開発者モードなしで直接選択できるようにしました。`DEBUG` パネルと `/api/debug/*` は引き続き開発者モード専用です。
- **レスポンシブ表示の修正**：デスクトップの `981px〜1075px` 幅および `760px` 未満の高さで画面が切れる問題を解消し、狭い・低いウィンドウでの上部バー、盤面、手札、Force、トラッシュ／デッキ配置、ロビー起動欄（`<= 1120px`）およびデッキ構築画面（`<= 980px`）の折り返しを調整しました。
- カードルールおよび AI モデルの重みに変更はありません。オンライン対戦では両プレイヤーとサーバーを v0.8.3 に更新してください。

## English

- **Lobby battle modes**: God View (`god`, for testing both sides yourself) and `AI vs AI` are now directly available in the Game Lobby without enabling Developer Mode. The `DEBUG` panel and `/api/debug/*` endpoints remain gated by Developer Mode.
- **Responsive layout fixes**: Fixed desktop clipping between `981px` and `1075px` wide and below `760px` tall. Tuned compact topbar, duel board, Force cards, deck/trash docks, lobby launch strip (`<= 1120px`), and deck-builder stacking (`<= 980px`).
- Card rules and AI model weights are unchanged. Both online clients and the server need v0.8.3.

## Downloads

- [Windows installer](https://github.com/TohmaN233/ZZ-Project/releases/download/v0.8.3/ZZ-Project-v0.8.3-Windows-Setup.exe)
- [Linux portable bundle](https://github.com/TohmaN233/ZZ-Project/releases/download/v0.8.3/ZZ-Project-v0.8.3-Linux.tar.gz)
- [Source package](https://github.com/TohmaN233/ZZ-Project/releases/download/v0.8.3/ZZ-Project-v0.8.3-source.zip)
- [Self-hosted multiplayer server](https://github.com/TohmaN233/ZZ-Project/releases/download/v0.8.3/ZZ-Multiplayer-v0.8.3.tar.gz)
- [SHA256 checksums](https://github.com/TohmaN233/ZZ-Project/releases/download/v0.8.3/SHA256SUMS.txt)

# v0.8.2 - High-Difficulty AI Combat Decisions

## 简体中文

- 困难档 AI 会评估对手能挡住几次进攻，减少用低 BP 随从白白撞上高 BP 防守者的情况。没有伤害的 0 DP 攻击不再被当作突破防线的打点。
- 可以指定阻挡者时，AI 会优先挑选能打赢的目标。它也会考虑连续进攻、攻击触发效果和能改变战果的 Flash，避免把单独施法就能获得的回血算成出击收益。
- 本次更新沿用原有模型权重和卡牌规则。联机双方和服务器需使用 v0.8.2。

## 日本語

- 最高難度 AI がブロック可能な回数を考慮し、低 BP のミニオンを一方的に失う攻撃を減らしました。ダメージを与えられない DP 0 の攻撃は防御を突破できる打点に数えません。
- ブロックする相手を指定できる場合は、バトルに勝てる相手を優先します。連続攻撃、アタック時効果、バトルの結果を変えるフラッシュを考慮し、単独で使える回復マジックの効果を攻撃の利点として扱わないようにしました。
- 学習済みモデルの重みとカードのルールに変更はありません。オンライン対戦では両プレイヤーとサーバーを v0.8.2 に更新してください。

## English

- The High-difficulty AI now checks how many attacks the opponent can block. It makes fewer trades that lose a low-BP attacker while leaving a stronger blocker intact. It no longer counts zero-DP attacks that deal no damage toward breaking through a defense.
- When it can choose the opposing blocker, the AI favors a battle it can win. It considers follow-up attacks, attack triggers and Flash effects that change combat outcomes. Healing available without attacking no longer justifies an otherwise losing attack.
- Model weights and card rules are unchanged. Both online clients and the server need v0.8.2.

## Downloads

- [Windows installer](https://github.com/TohmaN233/ZZ-Project/releases/download/v0.8.2/ZZ-Project-v0.8.2-Windows-Setup.exe)
- [Linux portable bundle](https://github.com/TohmaN233/ZZ-Project/releases/download/v0.8.2/ZZ-Project-v0.8.2-Linux.tar.gz)
- [Source package](https://github.com/TohmaN233/ZZ-Project/releases/download/v0.8.2/ZZ-Project-v0.8.2-source.zip)
- [Self-hosted multiplayer server](https://github.com/TohmaN233/ZZ-Project/releases/download/v0.8.2/ZZ-Multiplayer-v0.8.2.tar.gz)
- [SHA256 checksums](https://github.com/TohmaN233/ZZ-Project/releases/download/v0.8.2/SHA256SUMS.txt)

# v0.8.1 - Mana Color Condition Fix

## 简体中文

- 修复 `騎士王蛇ペンドラゴン`（`purple_00_00_04_06`）配置时统计紫 Mana 漏算退回 Base 的紫色 Field Minion 与换色紫 Mana 的问题，并同步修复 PC01 / PC03 / PC04 与引擎中同类 Mana/卡牌颜色判断漏查 `printed_color` 或绕过 `_mana_color_of` 的问题。
- 包含 v0.8.0 更新的基于当前完整卡池训练的最高难度 AI 及全部规则与演出修复。
- 联机双方和服务器需要使用 v0.8.1。

## 日本語

- `騎士王蛇ペンドラゴン`（`purple_00_00_04_06`）の【配置時】紫マナ枚数判定で、ベースにある紫のフィールドミニオンや色変更されたマナが数えられない不具合および、PC01 / PC03 / PC04・エンジン内の同種のマナ色・カード色判定漏れを修正しました。
- v0.8.0 で更新された現行カードプール学習済みの最高難度 AI および各種ルール・演出修正を含みます。
- オンライン対戦では両プレイヤーとサーバーを v0.8.1 に更新してください。

## English

- Fixed `The KnightSnake Pendragon` (`purple_00_00_04_06`) failing to count purple Field Minions in Base or color-swapped Purple Mana on placement, and fixed similar mana/card color checks across PC01, PC03, PC04, and the engine that skipped `printed_color` or `_mana_color_of`.
- Includes the v0.8.0 upgraded full-card-pool High-difficulty AI and rules/UI fixes.
- Both online clients and the server need v0.8.1.

## Downloads

- [Windows installer](https://github.com/TohmaN233/ZZ-Project/releases/download/v0.8.1/ZZ-Project-v0.8.1-Windows-Setup.exe)
- [Linux portable bundle](https://github.com/TohmaN233/ZZ-Project/releases/download/v0.8.1/ZZ-Project-v0.8.1-Linux.tar.gz)
- [Source package](https://github.com/TohmaN233/ZZ-Project/releases/download/v0.8.1/ZZ-Project-v0.8.1-source.zip)
- [Self-hosted multiplayer server](https://github.com/TohmaN233/ZZ-Project/releases/download/v0.8.1/ZZ-Multiplayer-v0.8.1.tar.gz)
- [SHA256 checksums](https://github.com/TohmaN233/ZZ-Project/releases/download/v0.8.1/SHA256SUMS.txt)

# v0.8.0 - Upgraded High-Difficulty AI

## 简体中文

- **最高难度 AI 更新**：使用当前完整卡池重新训练，整体强度高于旧版本，且打法更具攻击性。
- **规则与前端体验修复**：修复部分卡牌触发范围（如 ソウルホース 等后退/攻击误触发）、公开检索卡（如 マッピーラット）敌方可见与检索加入手牌展示特效、扣血后攻击线残留与血量未即时刷新、Core 破坏碎裂消失特效，以及攻击时临时阻挡限制不再误播 buff 特效。
- 联机双方和服务器需要使用 v0.8.0。

## 日本語

- **最高難度 AI を更新**：現在のカードプール全体で再学習し、従来より強く、より攻撃的なプレイを行うようになりました。
- **ルールと演出の修正**：一部カードの誘発条件（ソウルホースの後退時表示やアタック時誘発の誤発動など）、公開サーチカード（マッピーラット等）の相手側表示と手札追加演出、ダメージ後の攻撃ライン残留とライフ更新、コア破壊の破砕・消滅演出、攻撃時の一時制限フラグに対する不要なバフ演出を修正しました。
- オンライン対戦では両プレイヤーとサーバーを v0.8.0 に更新してください。

## English

- **High-Difficulty AI Update**: Retrained on the current card pool—stronger and more aggressive than previous releases.
- **Rules & Frontend Fixes**: Scoped self-only retreat/attack triggers (such as Soulhorse and similar cards), fixed opponent visibility for public deck searches (such as Mappirat) with a reveal-to-hand flight effect, fixed attack-line cleanup and life updates after damage, added Core shatter-and-vanish handling, and silenced buff VFX for temporary attack-only restriction flags.
- Both online clients and the server need v0.8.0.

## Downloads

- [Windows installer](https://github.com/TohmaN233/ZZ-Project/releases/download/v0.8.0/ZZ-Project-v0.8.0-Windows-Setup.exe)
- [Linux portable bundle](https://github.com/TohmaN233/ZZ-Project/releases/download/v0.8.0/ZZ-Project-v0.8.0-Linux.tar.gz)
- [Source package](https://github.com/TohmaN233/ZZ-Project/releases/download/v0.8.0/ZZ-Project-v0.8.0-source.zip)
- [Self-hosted multiplayer server](https://github.com/TohmaN233/ZZ-Project/releases/download/v0.8.0/ZZ-Multiplayer-v0.8.0.tar.gz)
- [SHA256 checksums](https://github.com/TohmaN233/ZZ-Project/releases/download/v0.8.0/SHA256SUMS.txt)

# v0.7.0 - EX03 and PC04 FORBIDDEN

## 简体中文

- 新增 EX03 的 61 张卡面和 PC04 FORBIDDEN 的 193 张卡面。
- 修复检索与回收对象筛选、满费用区和满场的效果置入，以及部分卡牌的事件顺序与结算。
- 联机双方和服务器需要使用 v0.7.0。

## 日本語

- EX03 のカード 61 枚と PC04 FORBIDDEN のカード 193 枚を追加しました。
- 検索と回収の対象、満杯時のカードの置き換え、効果の解決順を修正しました。
- オンライン対戦では両プレイヤーとサーバーを v0.7.0 に更新してください。

## English

- Added 61 EX03 card faces and 193 PC04 FORBIDDEN card faces.
- Fixed legal targets in search and recovery prompts, replacements at full Base or Field capacity, and effect timing for several cards.
- Both online clients and the server need v0.7.0.

## Downloads

- [Windows installer](https://github.com/TohmaN233/ZZ-Project/releases/download/v0.7.0/ZZ-Project-v0.7.0-Windows-Setup.exe)
- [Linux portable bundle](https://github.com/TohmaN233/ZZ-Project/releases/download/v0.7.0/ZZ-Project-v0.7.0-Linux.tar.gz)
- [Source package](https://github.com/TohmaN233/ZZ-Project/releases/download/v0.7.0/ZZ-Project-v0.7.0-source.zip)
- [Self-hosted multiplayer server](https://github.com/TohmaN233/ZZ-Project/releases/download/v0.7.0/ZZ-Multiplayer-v0.7.0.tar.gz)
- [SHA256 checksums](https://github.com/TohmaN233/ZZ-Project/releases/download/v0.7.0/SHA256SUMS.txt)

# v0.6.0 - PC03

## 简体中文

- 更新 PC03 卡包。
- 建议旧玩家重新下载 [最新资源包](https://drive.google.com/drive/folders/1R8NwBsR2QBvDHUwynZqLooZYI8TlX8TZ)，旧包可能缺少 PC03 Token 卡图。关闭游戏后，把安装目录的 `asserts` 文件夹改名备份，再启动游戏即可按提示下载；也可手动解压新版资源包。卡组与回放保存在 `data/`，请保留该目录。
- 联机双方和服务器需要使用 v0.6.0。

## 日本語

- PC03 カードパックを更新しました。
- 以前のアセットには PC03 のトークン画像が不足している場合があります。[最新版のアセット](https://drive.google.com/drive/folders/1R8NwBsR2QBvDHUwynZqLooZYI8TlX8TZ)を再ダウンロードしてください。ゲームを終了し、インストール先の `asserts` フォルダーを別名でバックアップしてから再起動すると、ダウンロードを選択できます。デッキとリプレイが入った `data/` は残してください。
- オンライン対戦では両プレイヤーとサーバーを v0.6.0 に更新してください。

## English

- Updated the PC03 card pack.
- Older assets may be missing PC03 token images. Download the [latest asset pack](https://drive.google.com/drive/folders/1R8NwBsR2QBvDHUwynZqLooZYI8TlX8TZ); alternatively, close the game, rename the existing `asserts` folder as a backup, and restart to download it automatically. Keep `data/`, which contains your decks and replays.
- Both online clients and the server need v0.6.0.

## Downloads

- [Windows installer](https://github.com/TohmaN233/ZZ-Project/releases/download/v0.6.0/ZZ-Project-v0.6.0-Windows-Setup.exe)
- [Linux portable bundle](https://github.com/TohmaN233/ZZ-Project/releases/download/v0.6.0/ZZ-Project-v0.6.0-Linux.tar.gz)
- [Source package](https://github.com/TohmaN233/ZZ-Project/releases/download/v0.6.0/ZZ-Project-v0.6.0-source.zip)
- [Self-hosted multiplayer server](https://github.com/TohmaN233/ZZ-Project/releases/download/v0.6.0/ZZ-Multiplayer-v0.6.0.tar.gz)
- [SHA256 checksums](https://github.com/TohmaN233/ZZ-Project/releases/download/v0.6.0/SHA256SUMS-PC02.txt)

# v0.5.4 - Online Reconnect and Replays

[简体中文](README.md) | [日本語](README.ja.md) | [English](README.en.md)

## 简体中文

- **断线重连**：较大的对战消息分段传输，避免重连时因消息超过单帧上限而失败。
- **对战日志与回放**：对局传输近期日志，完整的本玩家可见记录自动保存在游戏目录的 `data/replays/`，可在“回放与训练”查看。断线期间缺失的数据会尝试补齐；未补齐时会标记为不完整。
- **联机版本**：双方客户端和服务器需要同步更新到 v0.5.4。服务器重启会结束正在进行的对局。

## 日本語

- **再接続**：大きな対戦メッセージを分割して送信し、単一フレームのサイズ制限による再接続失敗を防ぎます。
- **対戦ログとリプレイ**：通信には最近のログを使い、プレイヤーに見える記録をゲームディレクトリの `data/replays/` に保存します。「リプレイとトレーニング」で確認できます。切断中のデータは再取得を試み、揃わなければ未完了と表示します。
- **オンラインのバージョン**：両プレイヤーのクライアントとサーバーを v0.5.4 に更新してください。サーバーの再起動時は進行中の対戦が終了します。

## English

- **Reconnects**: Large match messages are sent in bounded fragments to avoid failures at the single-frame size limit.
- **Battle logs and replays**: Live messages carry recent logs. Player-visible recordings are saved in `data/replays/` inside the game directory and can be opened in Replay & Training. Missing data is recovered after reconnect when available; incomplete recordings are labeled.
- **Online versions**: Both clients and the server must be updated to v0.5.4. Restarting the server ends matches in progress.

## Downloads

- [Windows installer](https://github.com/TohmaN233/ZZ-Project/releases/download/v0.5.4/ZZ-Project-v0.5.4-Windows-Setup.exe)
- [Linux portable bundle](https://github.com/TohmaN233/ZZ-Project/releases/download/v0.5.4/ZZ-Project-v0.5.4-Linux.tar.gz)
- [Source package](https://github.com/TohmaN233/ZZ-Project/releases/download/v0.5.4/ZZ-Project-v0.5.4-source.zip)
- [Self-hosted multiplayer server](https://github.com/TohmaN233/ZZ-Project/releases/download/v0.5.4/ZZ-Multiplayer-v0.5.4.tar.gz)
- [SHA256 checksums](https://github.com/TohmaN233/ZZ-Project/releases/download/v0.5.4/SHA256SUMS-PC02.txt)

# v0.5.3 - Rules and Online Reliability

[简体中文](README.md) | [日本語](README.ja.md) | [English](README.en.md)

## 简体中文

- **圣之 Force**：保护符合条件的己方怪物，使其不会被通过加护赋予对手怪物的选择效果选中。
- **恩里科**：效果顺序调整为双方先弃牌，再抽牌。
- **断线重连**：联机断线后最多自动重连 5 次，并保留房间码。
- **对局日志**：当前对局中的战斗日志和结果页日志均支持分页查看。
- **联机版本**：新客户端和新服务器版本需要同步，双方客户端与服务器应使用相同版本。

## 日本語

- **聖の Force**：条件を満たす自分のミニオンを保護し、加護によって相手のミニオンに付与された選択効果の対象にならないようにします。
- **エンリコ**：効果の順序を変更し、両プレイヤーが先に捨ててからカードを引きます。
- **切断後の再接続**：最大 5 回まで自動再接続し、ルームコードを保持します。
- **対局ログ**：対戦中と結果画面のバトルログをページ分けして表示します。
- **オンライン対戦のバージョン**：新しいクライアントとサーバーは同じバージョンに揃えてください。

## English

- **Holy Force**: Protects eligible friendly minions from targeting effects granted to opposing minions by a Blessing.
- **Enrico**: Both players now discard first, then draw.
- **Reconnects**: Online play retries a disconnected session up to five times and preserves the room code.
- **Battle logs**: Logs are paginated during the current match and on the results page.
- **Online versions**: New client and server releases must be kept in sync; both clients and the server should use the same version.

## Downloads

- [Windows installer](https://github.com/TohmaN233/ZZ-Project/releases/download/v0.5.3/ZZ-Project-v0.5.3-Windows-Setup.exe)
- [Linux portable bundle](https://github.com/TohmaN233/ZZ-Project/releases/download/v0.5.3/ZZ-Project-v0.5.3-Linux.tar.gz)
- [Source package](https://github.com/TohmaN233/ZZ-Project/releases/download/v0.5.3/ZZ-Project-v0.5.3-source.zip)
- [Self-hosted multiplayer server](https://github.com/TohmaN233/ZZ-Project/releases/download/v0.5.3/ZZ-Multiplayer-v0.5.3.tar.gz)
- [SHA256 checksums](https://github.com/TohmaN233/ZZ-Project/releases/download/v0.5.3/SHA256SUMS-PC02.txt)

# v0.5.2 - Deck Storage and Diagnostics

[简体中文](README.md) | [日本語](README.ja.md) | [English](README.en.md)

## 简体中文

- **Windows 卡组保存**：卡组保存在安装目录的 `data/decks/`。首次启动时从旧的 `%APPDATA%\zenonzard-clone\game-data\decks\` 迁移卡组，保留原文件作为备份；冲突卡组不会被覆盖。
- **换手选牌**：选择卡牌时不再遮挡相邻卡牌。
- **启动诊断**：启动失败时显示诊断信息。
- **卸载保护**：为保护玩家数据，卸载时可能保留部分程序资源。
- **联机兼容性**：联机握手要求双方客户端和所连接服务器的 `applicationVersion` 完全相同；连接前请确认三方版本一致。此规则也适用于自建服务器。
- **此前功能**：继续包含 v0.5.1 的一键将当前编辑器重置为空白新卡组功能（不会删除已保存卡组），以及 v0.5.0 加入的 EX02C/SAO 70 张卡（含 2 张 CAMPAIGN 卡）和对应的 EX02 原版卡面。

## 日本語

- **Windows のデッキ保存**：インストール先の `data/decks/` に保存します。初回起動時に従来の `%APPDATA%\zenonzard-clone\game-data\decks\` から移行し、元ファイルをバックアップとして残します。競合するデッキは上書きしません。
- **初手交換時のカード選択**：カードを選択しても隣のカードが隠れなくなりました。
- **起動時の診断**：起動に失敗した場合、診断情報を表示します。
- **アンインストール時の保護**：データを保護するため、一部のプログラム関連ファイルが残る場合があります。
- **オンライン互換性**：双方のクライアントと接続先サーバーの `applicationVersion` が完全に一致する必要があります。接続前に三者のバージョンを確認してください。自設サーバーにも同じルールが適用されます。
- **既存機能**：v0.5.1 の空の新規デッキへのワンクリックリセット（保存済みデッキは削除されません）と、v0.5.0 で追加した EX02C/SAO の 70 枚（CAMPAIGN 2 枚を含む）および対応する EX02 オリジナルカード面も引き続き含まれます。

## English

- **Windows deck storage**: Decks are stored in `data/decks/` inside the installation directory. On first launch, decks are migrated from the legacy `%APPDATA%\zenonzard-clone\game-data\decks\` folder, with the original files kept as backups; conflicting decks are not overwritten.
- **Opening mulligan selection**: Selecting a card no longer obscures neighboring cards.
- **Startup diagnostics**: Diagnostic information is displayed when startup fails.
- **Uninstall protection**: Some program resources may remain after uninstall to protect player data.
- **Online compatibility**: Both clients and the connected server must report exactly the same `applicationVersion`. Check all three before connecting. The same rule applies to self-hosted servers.
- **Existing features**: The v0.5.1 one-click reset to a blank deck (without deleting saved decks) and the 70 EX02C/SAO cards added in v0.5.0, including two CAMPAIGN cards and their corresponding EX02 original faces, remain included.

## Downloads

- [Windows installer](https://github.com/TohmaN233/ZZ-Project/releases/download/v0.5.2/ZZ-Project-v0.5.2-Windows-Setup.exe)
- [Linux portable bundle](https://github.com/TohmaN233/ZZ-Project/releases/download/v0.5.2/ZZ-Project-v0.5.2-Linux.tar.gz)
- [Source package](https://github.com/TohmaN233/ZZ-Project/releases/download/v0.5.2/ZZ-Project-v0.5.2-source.zip)
- [Self-hosted multiplayer server](https://github.com/TohmaN233/ZZ-Project/releases/download/v0.5.2/ZZ-Multiplayer-v0.5.2.tar.gz)
- [SHA256 checksums](https://github.com/TohmaN233/ZZ-Project/releases/download/v0.5.2/SHA256SUMS-PC02.txt)

Package sizes and SHA-256 values are recorded in [PUBLIC_RELEASE_MANIFEST.json](PUBLIC_RELEASE_MANIFEST.json).
See [INSTALL.md](INSTALL.md) for setup and [docs/ONLINE.md](docs/ONLINE.md) for online play and self-hosting.

## Earlier release: v0.5.0 - EX02C/SAO and Duel Improvements

### 简体中文

- **EX02C/SAO 卡池**：加入 70 张卡（含 2 张 CAMPAIGN 卡）及其对应的 70 张 EX02 原版卡面，两种卡面可在各自卡包中检索。
- **规则与搜索**：完善 EX02C 的スイッチ、连锁与效果激活时点处理；修复卡包检索和 Force 搜索问题。
- **对战反馈**：改进战斗结果与相关状态反馈，并调整伤害、格挡和卡牌区域变化的前端视觉表现。

### 日本語

- **EX02C/SAO カードプール**：CAMPAIGN 2 枚を含む 70 枚と、対応する EX02 オリジナルカード面 70 枚を追加しました。それぞれのカードパックから検索できます。
- **ルールと検索**：EX02C のスイッチ、連鎖、効果発動タイミングの処理を改善し、カードパック検索と Force 検索の問題を修正しました。
- **対戦中のフィードバック**：戦闘結果と関連状態の表示を改善し、ダメージ、ブロック、カードのゾーン移動に合わせてフロントエンドの視覚表現を調整しました。

### English

- **EX02C/SAO card pool**: Adds all 70 cards, including two CAMPAIGN cards, plus their 70 corresponding EX02 original faces. Each face can be searched in its respective card pack.
- **Rules and search**: Improves EX02C switch, chain, and effect activation timing, and fixes card-pack catalog and Force search issues.
- **Duel feedback**: Improves battle result and state feedback, with frontend visuals tuned to damage, blocks, and card zone transitions.
