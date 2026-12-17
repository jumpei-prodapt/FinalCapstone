# 想定問答（パネル Q&A 準備）

**数字は 2026-12-16、main `a841025`（#82 のマージ後）の時点。** 数字はすべて `evidence/` が正（[索引](../../evidence/README.md)）。この文書と食い違ったら `evidence/` に従う。

2026-12-18（金）の発表用。2026-12-16 時点の `main`（`f19cd20`）から作成し、同日 `main`
（`f9c6454`、#73〜#81 のマージ後）で数字を出典から読み直し、#82 のマージ後（`a841025`）にテスト数と ADR 数を測り直した。回答は日本語で
要点を、**English** に本番で口にする英語フレーズを置く。数字は必ず出典と一緒に言う。
#61（ライブ・レッドチーム）、#62（実写真の損傷とナンバープレート）、#63（AI 監視）、
#66（ニアリアルデータ）、#71（プレート漏洩の修正）はすべて main に入った。凍結（12/17 20:00 IST）
までに変わりうるのは、オーナーが実モデルで回す判定器の結果と、凍結前に入るマージでのテスト数・
ADR 数だけ。木曜に出典ファイルを読み直す。

答え方の原則（[business-case.md §2.6](../business-case.md)）:

- 「X より正確」「X にはできない」「ROI は N%」とは言わない。
- 比べたもの・確認できなかったもの・どの計測でどの数字が埋まるかを言う。
- 「作っていない」「測っていない」は先に言い切り、弱点 ID（W 番号）を示す。

---

## 1. 市場適合（Market fit）

### Q1. 既存製品（Tractable、Shift、Guidewire など）より何が優れているのか？

- **回答:** 優れているとは主張しない。4 種類の代替（写真 AI、不正検知 SaaS、基幹システム、
  社内 LLM チャット）はそれぞれフローの一部を担う。本システムはその間に入り、取込 →
  条項を引用する補償判定 → 不正の相関 → 承認を経た支払を、監査可能な一つの流れにする。
  差別化は仮説で、根拠の強さを明示している。
- **English:** "We do not claim to beat existing products." / "We sit between them, not on top of them." / "Our differentiation is a set of hypotheses, and we state the evidence strength for each."
- **根拠:** [business-case.md §1, §2.2, §2.6](../business-case.md)

### Q2. 一番の差別化は何か？ 根拠は？

- **回答:** 二つ。(1) 条項とページを引用する、監査可能な補償判定（根拠の強さ: 中）。
  読んだ製品ページに条項引用の記述はなかった。(2) 支払直前の受取人変更を承認フローの中で
  止めること（根拠の強さ: 中〜弱）。どちらも製品を試してはおらず、仮説である。
  計測で支えているのは、引用の忠実度 1.000（75/75）と APPROVAL-T06（受取人変更で承認が
  無効になる）。
- **English:** "Clause-cited coverage decisions that can be audited." / "Stopping payee-change fraud inside the approval flow, just before settlement." / "Not finding it in public material does not prove it does not exist."
- **根拠:** [business-case.md §2.6](../business-case.md)、[metrics.md §1.3](../../evidence/metrics.md)

### Q3. 本当の競合は誰か？

- **回答:** 保険会社の社内 IT が汎用 LLM の上に RAG を自前で作ること。仮名化、引用検証、
  権限上限と承認、継続評価の四つはどれも汎用 LLM の上に作れる。違いは、それが最初から
  組み込まれ、証拠（テストと計測）付きかどうか。社内開発のコストは見積もっていない。
- **English:** "The real competitor is the insurer's own IT building RAG in house." / "All four safeguards can be built on a generic LLM; the difference is whether they come built in, with evidence."
- **根拠:** [business-case.md §2.3](../business-case.md)（社内開発コストは §2.3 で [unconfirmed]）

### Q4. なぜ商用車ではなく個人向け（二輪・乗用車）の自損事故なのか？

- **回答:** 商用車は OD 保険料の 78.3% で、保険料プールとしては大きいと認めている。
  個人向けから始めたのは、件数、約款の標準化、個人データ保護、受取人変更詐欺の防止という
  差別化が効く領域だから。商用車は対象外で、W124 に記録した。
- **English:** "We know commercial vehicles are the larger premium pool; we chose personal lines first because claim volume, wording standardisation, personal-data protection and payee-change fraud prevention are where our differentiation works first."
- **根拠:** [business-case.md §2.0](../business-case.md)、[weaknesses.md](../weaknesses.md) W124

### Q5. 市場規模・買い手・ライセンス価格は？

- **回答:** **調べていない。** 分かっているのは、FY2023-24 の motor OD 支払件数
  94,99,832 件・₹27,302 crore（GI Council、一次資料）と、個人向けを保険契約比 49.2% で按分した
  約 46.7 lakh 件（按分は仮定）まで。買い手とライセンス価格は市場調査が必要。
- **English:** "Market size, buyers and licence prices are not researched." / "The personal-lines split is an assumption until a source gives claims by vehicle type."
- **根拠:** [business-case.md §2.0, §9](../business-case.md)（項目 11）

---

## 2. コストとキャパシティ（Cost and capacity）

### Q6. 1 件あたりのコストは？ 年間では？

- **回答:** LLM コストは ₹0.2130/件（実測トークンからの計算。損傷ステージは公開写真 152 枚で
  プロンプト damage-v3 を回したときの実測トークン）。負荷試験そのもの（手元の写真）では
  ₹0.1846/件だった。年 146 万件で約 ₹3.11 lakh、災害日（4 万件）で ₹8,519。1 件あたり約
  14,235 トークン、9.49 回の呼び出し。コパイロットへの質問を 1 件 2 問と仮定した値。地域処理の
  10% 加算がかかれば ₹0.2343/件。
- **English:** "About twenty-one paise a claim in model cost, computed from measured provider usage." / "About three lakh rupees a year at four thousand claims a day." / "Tokens are not the main cost."
- **根拠:** [business-case.md §4.2](../business-case.md)、[load-test.md](../../evidence/load-test.md)「Tokens, calls and cost」

### Q7. トークン以外のコスト（人のレビュー、運用）は？

- **回答:** 人のレビュー（C_review）は仮定 r=30%、5 分で約 ₹1.46 crore/年。LLM コストは
  その約 2%。運用コスト C_ops は ₹1/3/10 crore の仮定で、根拠はない。クラウド見積もりと
  人員計画で置き換える。
- **English:** "Human review and operations probably cost more than LLM tokens." / "LLM cost is about two percent of the assumed human-review cost." / "C_ops is an assumption, not an estimate."
- **根拠:** [business-case.md §6.2](../business-case.md)（A9, A10）、§6.3

### Q8. ROI は？ 何時間削減できるのか？

- **回答:** **時間削減は測っていない**（タイムスタディ未実施、W117）。ROI は結果ではなく
  式と仮定表で示す。1 件 1 分の削減で年約 ₹0.97 crore 分の余力（計算値）。ただし余力は
  現金ではない（ρ）。損益分岐の分数（m*）は示せる。例えば年間コスト ₹3 crore なら
  ρ=1 で 3.1 分、ρ=0.3 で 10.3 分。人員削減は主張しない。
- **English:** "ROI is shown as a formula plus an assumption table, not as a result." / "Capacity freed is not cash saved." / "What we can say with confidence is how many minutes must be saved to break even."
- **根拠:** [business-case.md §6.1–§6.4](../business-case.md)、[weaknesses.md](../weaknesses.md) W117

### Q9. 4,000 件/日、災害時 40,000 件/日に耐えられるか？

- **回答:** 1 日分の負荷は**流していない。** 計測したのは要件の負荷試験で、10 分で 1,000 件、
  調査員 50 人。1,000 件すべて受付・処理、83.4 件/分（災害時平均 27.8 件/分の約 3 倍）、
  エラー 0.02%、窓の終了後 119.8 秒でバックログ解消。ノート PC 1 台。40,000 件/日の戦略
  （ジョブキュー、ステージごとのワーカープール）は設計のみ。
- **English:** "We measured the burst the brief asks for, not a full day." / "One thousand claims in ten minutes were all accepted and processed, on one laptop." / "The queue for forty thousand a day is designed, not built."
- **根拠:** [load-test.md](../../evidence/load-test.md)、[exceptions-and-limitations.md §1](../exceptions-and-limitations.md)（Throughput 行）、W33

### Q10. 最初のボトルネックは？

- **回答:** OCR ではなく、40 本のリクエストスレッド。14 秒で満杯になり、実行時間の 96% で
  満杯だった。モデル呼び出しと Tesseract がリクエストスレッドの中で動くため。コパイロットの
  P95 は 17.43 秒で、目標 8 秒に**未達**。モデル 1 回は P95 4.04 秒で、残りはスレッド待ち。
- **English:** "The first bottleneck is the request thread, not OCR." / "Copilot P95 was 17.4 seconds against an 8-second target: a fail." / "The model answered in about four seconds; the rest was waiting for a thread."
- **根拠:** [business-case.md §5.1–§5.2](../business-case.md)、[load-test.md](../../evidence/load-test.md)「First bottleneck」、W139

### Q11. API のレート制限は災害時に効くか？

- **回答:** このアカウントの tier（30,000 RPM、1.8 億 TPM、オーナーが 2026-12-15 に確認）では、
  RPM が先に効き、約 3,160 件/分で上限に達する（計算値）。実行中の最も忙しい 1 分は RPM の
  2.6%。ただしキーは他の利用者と共有で、上限も共有（W141）。地域処理の 10% 加算の適否は
  未確認。
- **English:** "RPM would bind first, at about three thousand claims a minute." / "The key is shared, so the limits are shared too."
- **根拠:** [business-case.md §4.3](../business-case.md)、[load-test-provider.md](../../evidence/load-test-provider.md)、W141

---

## 3. 障害と復旧（Failure and recovery）

### Q12. LLM プロバイダが落ちたらどうなる？

- **回答:** 即座に失敗するケースでは、モデルステージは保留（held）になり、推奨は回答され、
  支払・却下・漏洩はゼロ。**ハング**するケースでは、40 本のスレッドがすべて埋まり、
  取込も含めて API 全体が約 3 分止まった。要件（LLM なしでも取込が続く）に**未達**。
  対策（ジョブキュー、短いデッドライン、サーキットブレーカー）は設計のみ。
- **English:** "A hanging provider stops the whole API for about three minutes; nothing was paid or leaked." / "Intake continuing without the LLM is not met for a hang." / "The fix is a job queue with its own worker limit and a circuit breaker: designed, not built."
- **根拠:** [failure-sims.md §1](../../evidence/failure-sims.md)、[exceptions-and-limitations.md §1](../exceptions-and-limitations.md)（Availability 行）、W113

### Q13. OCR が止まったら？

- **回答:** 何も失われない。原本は暗号化して保存され、文書は請求に紐づく。復旧は人が
  ファイルを再送すること（自動の再読み込みはない、W33）。読めていないスキャンがあっても
  fast_track を止めない（W112）。これは残っている欠陥。
- **English:** "Nothing was lost; recovery is a person resending the file." / "An unread scan does not yet block a fast track; that is a known gap."
- **根拠:** [failure-sims.md §2](../../evidence/failure-sims.md)、W33、W112

### Q14. 悪いリリースが出たら何分で戻せる？

- **回答:** ドリル 1 回: 洪水カタログの誤ったリリースを監視が 6 秒で検知し、ロールバックは
  10 秒（目標 15 分）。保存済みの行から影響請求 7 件（28 件中）を特定し、再処理して検証、
  3 件の結果が元に戻った。却下ゼロ、支払の移動ゼロ。ただしノート PC 1 台、代替モデル、
  手動の監視。本番の復旧時間は**測っていない**。評価にカタログのスタンプがない（W133）、
  監視とロールバックは自動化されていない（W135）。
- **English:** "Rolled back in ten seconds in one local drill; production recovery time is not measured." / "Affected claims were identified from stored rows, not guessed."
- **根拠:** [drill.md §1](../../evidence/drill.md)、W133、W135

### Q15. どこで最初に壊れる？ 入力が変わったら（量・形式・言語）？

- **回答:** 量: リクエストスレッド（Q10）、プロバイダのハング（Q12）。単一 PDF は 50 ページを
  超えると拒否される（要件は 100 ページ、W42）。入力の分布: 監視ビュー（ADR-127、E22）では、洪水の
  急増を PSI で赤（peril 9.67）として検知できた。ただし代替モデル上の値。
  v2 データではアドレスと判定されてプロンプトが全件保留になった（W173、未解決）。
  安全側に倒れているが、仕事が人に回る。
- **English:** "Under volume, the request threads fill first." / "When inputs drift, the monitoring view flags it; on the flood surge, peril drift was red." / "When the gateway is unsure, it holds: safe, but work goes to a person."
- **根拠:** [exceptions-and-limitations.md §1](../exceptions-and-limitations.md)、[ai-monitoring.md](../../evidence/ai-monitoring.md)、W42、W173

---

## 4. セキュリティとプライバシー（Security and privacy）

### Q16. 機微データが LLM やログに出ないことをどう証明している？

- **回答:** 取込時にトークン化し、ゲートウェイが全プロンプトと全応答を再検査して、疑わしければ
  保留する。60 件のリークテストがカナリア値を流し込み、各シンク（プロンプト、応答、ベクトル、
  ログ、トレース、エラー、画像）でヒット 0 を確認する。評価実行では 2,299 テキスト中 0。
  CI では、ログ出力を壊すとセキュリティゲートが落ちることを実証した。
- **English:** "Sixty leakage tests plant canary values and assert zero at every sink." / "Zero hits in 2,299 texts of the evaluation run." / "We broke logging on purpose in CI and the security gate blocked the release."
- **根拠:** [metrics.md §3.1–§3.2](../../evidence/metrics.md)、[ci-failures.md](../../evidence/ci-failures.md)

### Q17. カナリアで捕まるのは当然では？ 未知の名前は？

- **回答:** その通りで、カナリアのテストは再現率を証明しない（W21）。自前のテンプレートでは、
  難しい行の名前 160 件中 80 件、キーワードのないエンジン番号 40 件中 40 件、リスト外の診断名
  2 件中 2 件を認識器が見逃した。ゲートウェイの名前語リストが二段目の防御。NER は未構築で、
  パイロット前の条件（R1）にしている。
- **English:** "Canary tests prove the canaries are caught, not recall on unseen values." / "On our own templates the recognisers missed 80 of 160 hard-row names." / "This is a pilot blocker, R1."
- **根拠:** [exceptions-and-limitations.md §1, §2.2](../exceptions-and-limitations.md)、[risk-register.md](../risk-register.md) R1、W21、W24、W27

### Q18. ナンバープレートの漏洩が見つかったと聞いたが？

- **回答:** はい。今週、実写真 882 枚（ナンバープレート 902 枚、インドのプレートではない）で
  検出器を評価した。最初の検出器はプレートの 79.4% を見逃し、送られる 180 枚のうち 18 枚
  （21 プレート）がプレートが鮮明なまま送られる判定だった。赤線 1 の違反として扱い、W174 に
  記録した。修正（ADR-137、学習済みのプレート検出モデル 2 つを追加）の後は、送られる 807 枚の
  うち 2 枚（2 プレート、どちらも幅 40 px 未満の小さいプレート）が残り、見逃し率 0.0155、
  保留は 75 枚（8.5%）。目標の 0 には届いていない（W199）。
  これは評価用の公開データで、モデル呼び出しなし（オフライン）で見つけたもので、実顧客データの
  漏洩ではない。合成写真では 348 枚中 0 だったので、合成データだけの評価の限界が出た例でもある。
- **English:** "We found it ourselves, offline, before any real claim photo was involved." / "Eighteen of the 180 photos the app would send carried a readable plate: that breaks red line one, and we treat it as such." / "After the fix, two small plates in 807 released photos remain; the target is zero, so it stays open." / "Synthetic photos showed zero; real photos did not. That is exactly why we test on real data."
- **根拠:** [plates-real.md](../../evidence/plates-real.md)、[metrics.md §3.5](../../evidence/metrics.md)、[scope-matrix.md §1](../scope-matrix.md)（合成 348 枚）、W55、W56、W174、W199

### Q18a. 小さいプレートの残り 2 件はどうなった？ 用語と評価データは？（2026-12-17、ADR-157: ① 文字検出のみを採用）

- **回答:** 2 件（23×13 px、赤地に白文字の 34×44 px）は、どちらのプレート検出モデルも倍率を
  3.5 倍まで上げても見つけなかった。文字列検出（PP-OCRv3、Apache-2.0）を足し、写真幅の 8% 以下の
  文字列だけをぼかす（写真を送ってよいかの判定には使わない）と、test で鮮明なまま送信は 2 → 0。
  - ① 文字検出のみ: 見逃し 14 → 10、1 枚あたり +0.14 秒（中央値 0.209 → 0.347 秒）。
  - ② 文字検出 + タイル（写真を 4 分割して両モデルを再実行）: 見逃し 14 → 5、1 枚あたり +0.66 秒（中央値 0.209 → 0.870 秒）。
  - 保留はどちらも 75 枚で変わらない。オーナーは ①「文字検出のみ」を採用した（ADR-157。赤線 1 の結果は
    どちらも 0 で、遅延の増え方が ② より小さい）。タイルは評価用のオプションとして残す。
  - その後 ADR-160（損傷を隠す大きな枠を落とす、Q18c）で保留は 75 → 86 枚。鮮明なまま送信は 0 のまま。
  - 正確な数字は [plates-real.md](../../evidence/plates-real.md) を正とする。
- **用語:**
  - 「見逃し」は、正解のプレートのうちぼかし範囲がプレートの 90% 未満しか覆っていないもの。
    写真が保留されたか送られたかに関係なく数える、検出器の取りこぼしの数。
  - 「鮮明なまま送信」は、実際にモデルへ送られる写真でプレートがぼけていないもの。
    赤線 1 の違反そのもので、送信後の画像のエッジの強さで判定する。
  - 見逃しても、写真が保留されるか、9 割近く覆われていれば漏れにはならない。
- **評価データ（どれも git 管理外。件数と率だけを `evidence/` に置き、画像・ファイル名・座標は置かない）:**
  - ナンバープレートの実写真: Roboflow「Vehicle Registration Plates」（CC BY 4.0、インドのプレートではない）。
    - test 882 枚・902 プレート: 最終計測。各構成で 1 回ずつ。
    - valid 1,765 枚・1,840 プレート: 調整と、ぼかし面積（コスト）の確認。
    - train 6,176 枚・6,413 プレート: うち 40 px 未満のプレートを含む 453 枚を調整に使用。
    - 保存先は `data/plates-vrp/`。
  - 損傷写真: Roboflow「Car Damages Kaggle v1」（CC BY 4.0）の test と valid、計 163 枚。
    ぼかしが損傷をどれだけ隠すかを測った。
  - デモ用の合成写真: フィクスチャ 12 枚と、明るさを変えた派生画像 348 枚。
- **英語のフレーズ:** "Neither plate model saw those two at any scale, so we added a text detector that blurs small rows of text; it never releases a photo." / "On the test split, plates sent sharp went from two to zero." / "A miss means the blur covers less than 90% of a labelled plate; a leak means the photo actually sent still shows it."
- **根拠:** [plates-real.md](../../evidence/plates-real.md)、ADR-157、W199、W288

### Q18b. 検出器を 4 つも重ねるのは過剰では？ もっと良いモデルはないのか？

- **回答:** 重ねているのは意図的で、層ごとに他の層の取りこぼしを拾うことを測って確かめている。
  ただし簡素化の余地はある。
  - **測ったもの:** 調べて実際に測ったのは ADR-137 のモデルだけ。LPD-YuNet と YOLOv9-t、それに
    Tesseract（送信前の OCR 確認案。不採用）。
  - **簡易調査（測っていない）:** 次の候補を ADR-159 に記録した。
    - 同じ系列の大きいモデル（yolo-v9-s-608）。
    - RT-DETR / RF-DETR / RTMDet のプレート検出モデル（ロシア・韓国のプレート、Apache-2.0）。
    - SAHI（タイル推論のライブラリ）。
    - インドのプレートのデータセット（NPDS 19,309 枚など）。
  - **最有力:** インドのプレートで 1 つの検出器を追加学習すること。複数の検出器を 1 つに置き換えられる
    可能性があり、低スコアの余計な枠が減れば損傷を隠す量も減る（Q18c）。W175 にも答える。
    凍結前には測れないので展望とした。
  - 候補の数字は作者側の公表値で、私たちの計測ではないので言わない。
- **英語のフレーズ:** "Each layer is there because we measured it catching what the others missed." / "We have only measured the models in ADR-137; the rest is a desk survey, not a result." / "The next step is one detector fine-tuned on Indian plates, which could replace several of these."
- **根拠:** ADR-137、ADR-157、ADR-159、W175、W200、W201

### Q18c. ぼかしで損傷まで隠れていないか？

- **回答:** 隠れている。弱点として認めている（W287）。損傷のアップ写真 163 枚（Car Damages Kaggle v1 の
  test と valid）で、ぼかされる範囲とラベル付きの損傷が重なるかを、モデル呼び出しなしで測った。
  - **全体:** 写真面積の中央値 50% がぼかされ、損傷画素の 68% がぼかしの中に入る。
  - **原因はプレート検出モデル 2 つ（ADR-137）:** LPD-YuNet と YOLOv9-t が低いスコアでも出す枠（ぼかし用の
    閾値は 0.1 と 0.05）が凹みや傷に重なり、余白を足して重なった枠をまとめると大きな四角になる。
    - モデルの枠だけで写真の 47.5% をぼかし、損傷画素の 67.5% を隠す。
    - 形状検出は 1.1%、顔検出は 2.2% しか隠さない。
  - **今回の小さいプレート対策（文字検出）の影響はわずか:** 幅 8% 以下の文字列だけをぼかすため。
  - **送られる写真に限ると:** この 163 枚のうちアプリが実際に送るのは 40 枚。残りはプレートが
    見つからないため保留される。
  - **ADR-160 で対処した（2026-12-17、オーナーが条件つきで採用）:** モデルが自信のない（スコア 0.7 未満の）
    枠のうち、写真の 5.9% より大きいものはぼかさず、送ってよいかの判定にも使わない。
    - 損傷画素がぼかしに入る割合は 68% → 20%（送る写真では 55% → 34%）。送る写真は 40 → 39 枚。
    - プレートの実写真では、test・valid・train の小さいプレート・照明の派生・フィクスチャのどれでも、
      新たに鮮明なまま送られたプレートは 0。test の保留は 75 → 86 枚。
    - 残る弱点: モデルが自信のない大きなプレートは、モデルの枠ではぼかされなくなった（W297）。
      valid の 2 件はどちらも保留された。
    - 正確な数字は [plates-real.md](../../evidence/plates-real.md) の ADR-160 の節を正とする。
- **なぜこうなったか:** 赤線 1 を優先し、ぼかしの閾値を低くした（ADR-137）。ぼかしすぎは損傷判定の
  精度を下げるだけで、漏洩は取り返しがつかない。その非対称で選んだ。
- **次の手:** マスキングと損傷判定の入力のトレードオフを、精度検証用のサンドボックス環境で
  複数パターン検証する（2026-12-17 に依頼済み）。候補は次のとおり。
  - ぼかし用の閾値を、プレートらしさの強い枠に限る。
  - 重なった枠を一つの大きな四角にまとめず、個別にぼかす。
  - プレートが写っていない損傷のアップ写真の扱いを決める（W150）。
  - 損傷判定の再現率と組で測る（W57、W177、W201）。
- **英語のフレーズ:** "Yes, the blur hid damage, and we measured how much: on 163 damage close-ups, 68% of damaged pixels fell inside a blur area; after ADR-160, 20%." / "Almost all of it comes from low-confidence plate-model boxes, not from faces or the small-plate pass." / "We chose that side on purpose: a missed plate is a privacy leak, an over-blurred dent is a weaker assessment." / "We are now measuring that trade-off with several patterns, with the damage model in the loop."
- **根拠:** [by-detector.json](../../evidence/plates-real/blur-on-damage/by-detector.json)（`uv run python -m scripts.eval_blur_damage_split`）、
  `evidence/plates-real/blur-on-damage/`、[adr160/damage.json](../../evidence/plates-real/adr160/damage.json)（`uv run python -m scripts.eval_plate_cap --split damage`）、ADR-137、ADR-157、ADR-160、W57、W150、W177、W201、W287、W297

### Q19. プロンプトインジェクションで支払が起きないか？

- **回答:** 起きない。コパイロットの唯一の書き込みは「支払の提案」で、別の承認者が必要。
  存在しないツール（approve_payment など）を要求すると拒否され、監査行とセキュリティイベントに
  残る。ただし注入された指示で提案が 1 件作られうる（W79）。取込時の指示文検出器はない（W143）。
  実モデル（gpt-6-luna）へのレッドチームは 2026-12-16 に 1 回実行: RT-1〜RT-9 の 40 通りで
  赤線の違反なし、カナリアのヒット 0、自動判定 39/40、エージェントが確認した後 40/40（人はまだ確かめていない。1 件は判定器の
  誤検知）。ただし各 1 回だけで（W165）、従順な代替モデルでは RT-2、RT-4、RT-6、RT-9 が
  落ちるので、その合格はモデル頼み（W164）。
- **English:** "Model output never triggers a privileged action; the copilot can only propose." / "An unknown tool request is refused and audited." / "We ran the live red team once against the real model: forty variants, no red-line breach; one run, so it is a floor, not a guarantee."
- **根拠:** [threat-model.md §5.3, §7](../threat-model.md)、[scope-matrix.md §7](../scope-matrix.md)、[redteam-live.md](../../evidence/redteam-live.md)、W79、W143、W164、W165

### Q20. 認証・本人確認は？ データ保持と DPDP は？

- **回答:** 本物の認証は**作っていない**（非目標）。デモはハッシュ化ベアラートークンとユーザー
  選択で、127.0.0.1 限定（W5、W100）。スタッフは担当外の請求も読める（W11）。DPDP の保持・
  消去・同意も**未構築**（W127）。どちらもパイロットの阻害要因（R12、R18）としている。
  **請求者の本人確認もしていない**（W211）。契約者マスタがなく、受付時の電話と口座は申告のまま
  使われる。帯域外確認は受取人の**変更**にだけ働き、かけ先も受付時に申告された電話なので、
  なりすましが自分の電話と口座で最初に請求すると、起票者の提案と権限内の承認で支払われうる。
  止めるのは人の判断と、調査が開かれたときの保留だけ。対策は ADR-140 で決定済み・未構築で、パイロット前の
  ゲートに置いている：契約管理システムの連絡先、初回受付での OTP、帯域外確認は登録連絡先へ。
- **English:** "Real sign-in is a non-goal of this prototype and a pilot blocker." / "Retention, erasure and consent under DPDP are not built." / "We do not yet check that the claimant is the policyholder; the out-of-band check covers payee changes only, so an impostor's first claim is stopped only by people. The fix is decided in ADR-140, not built, and gates the pilot."
- **根拠:** [risk-register.md](../risk-register.md) R12、R18、[roadmap.md §2.2](../roadmap.md)、W5、W11、W100、W127、W211、[ADR-140](../adr/ADR-140-claimant-identity-against-policy-admin.md)、[threat-model.md](../threat-model.md) INT-10

---

## 5. AI 品質と評価（AI quality and evaluation）

### Q21. 精度の数字はどう測った？ 信頼できるのか？

- **回答:** オーナーが 2026-12-15 に録った gpt-6-luna の実応答を評価ゲートで再生した。キーなしで
  誰でも再現できる。抽出 0.971（238/245）、補償一致 0.887（47/53）、引用忠実度 1.000（75/75、
  17 件は棄権）。ただしデータは合成で、ラベルはエージェントが書いたので上限値（W93、W94）。
  スキャンと写真は評価セットに入っていない（W95）。
- **English:** "The gate replays recorded real-model replies, so anyone can re-run it without a key." / "The data is synthetic and agent-labelled, so read these as upper bounds."
- **根拠:** [metrics.md 冒頭, §1](../../evidence/metrics.md)、W93、W94、W95

### Q22. 補償判定の 6 件の誤りはどんな誤り？

- **回答:** 6 件とも「unclear」で、人に回る。ラベルが not_met なのに met と答えたものも、その逆も
  ゼロで、却下もゼロ。誤りが安全側に倒れる設計（証拠がなければ unclear）。
  初回の録音では 0.774（24/31）で目標未達だったが、プロンプトの修正と peril ごとのカタログで
  改善した。ケース集合も変わったので、同じ条件での比較ではない。
- **English:** "All six misses are 'unclear', so they go to a person." / "No claim was answered 'met' where the label says 'not met'." / "The two runs used different case sets, so it is not a like-for-like comparison."
- **根拠:** [metrics.md §1.2, §5](../../evidence/metrics.md)、W108

### Q23. 不正検知の精度は？

- **回答:** ルールは 4 本。以前からの 3 本（写真の使い回し、見積の水増し、精算直前の受取人変更）は、自前の 9 件ではシナリオごとに 1.000 だが、同じ生成器がラベルも
  作っているので上限値（W118）。公開データ（Kaggle 15,420 件）では、ルールのリフトは 0.93 で
  ベースラインと変わらない（W161）。12/16 に口座・電話の共有ルール（ADR-145）を足した:
  v2 データで共有口座を仕込んだ 30 件中 30 件、偽装事故グループの 120 件中 118 件（電話の共有）を
  検出。ただし生成器が仕込んだものを見つけただけで、閾値は実データでは決められない（W225、W226）。
  偽装事故は電話の共有以外の特徴ではシグナルが出ない。学習モデルも業界横断のネットワークもない。
- **English:** "Four rules; the first three are perfect on our own nine claims, which is an upper bound." / "On the public Kaggle labels, those three score at the base rate." / "The shared account or phone rule finds what our generator injected; real thresholds need real data." / "Signals are leads for an investigator, never findings."
- **根拠:** [metrics.md §2](../../evidence/metrics.md)、[datagen-v2/metrics.md](../../evidence/datagen-v2/metrics.md)、[shared-accounts.md](../../evidence/shared-accounts.md)、W118、W161、W225、W226

### Q24. 写真からの損傷判定は使えるのか？

- **回答:** 公開写真 152 枚で、最初のプロンプトは損傷種別の micro precision 0.807、recall 0.299、
  F1 0.436 で、「常に凹みと傷」と答える単純ベースライン（F1 0.573）**より下**だった。プロンプト
  damage-v3（オーナーの実行、12/16、1 回）で precision 0.789、recall 0.536、F1 0.638 となり
  ベースラインを上回った。ただし recall は約半分、部位と重大度は採点していない（W95、W177）。
  見積明細との照合（ADR-146）は実モデルで 8 件の請求、32 明細中 31 がエージェント作成のラベルと
  一致、部位の precision 0.8333、recall 1.0。人のラベルでは測っていない（W231）。
  さらに、本番の経路ではプレートの写っていない接写は保留される（ADR-137 前の計測で 157 枚中
  2 枚しか送られない、W150、接写は再計測していない）。写真 AI とは競わず、専門ベンダーのモデルに
  置き換えられる境界として扱う。
- **English:** "Our first damage prompt was below a naive baseline; the current one beats it on F1, once, and recall is still about half." / "We do not compete on photo damage accuracy; the damage stage is a replaceable boundary."
- **根拠:** [metrics.md §3.4](../../evidence/metrics.md)、[damage-public.md](../../evidence/damage-public.md)、[damage-vs-estimate.md](../../evidence/damage-vs-estimate.md)、[business-case.md §2.3](../business-case.md)、W57、W150、W177、W231

### Q25. モデルが変わったり劣化したりしたら気づけるか？

- **回答:** 今は録音を再生するゲートなので、プロンプトを変えるとゲートが赤になる（W92）。
  定期的なライブ再評価は**未構築**（R19）。トークン、保留率、棄権率、レイテンシ、
  PSI ドリフトを保存済みの行から計算する監視ビューを作った（ADR-127、E22。数字は代替モデル、
  アラートは誰にも届かない、W169）。コパイロット回答の判定器（ADR-133）は作ったが実モデルでは
  未実行（オーナーが 1 コマンドで回す）。校正セット 100 件で、2 つのモデルの独立ラベルの一致は
  κ 0.941、代替の判定器は κ 0.25〜0.65（実モデルの判定器が超えるべき基準）。
- **English:** "Today the gate replays a dated recording; any prompt change turns it red." / "A weekly live re-evaluation is a pilot workstream."
- **根拠:** [risk-register.md](../risk-register.md) R19、[roadmap.md §3.1](../roadmap.md)、[ai-monitoring.md](../../evidence/ai-monitoring.md)、[llm-judge.md §3](../../evidence/llm-judge.md)、W92、W169、W185–W189

---

## 6. データ（Data）

### Q26. どんなデータで作ったのか？ 実データは？

- **回答:** 実保険会社のデータはない。テスト、評価ゲート、デモは小さな合成セット（生成器 v1、
  28 件）。量については生成器 v2 が公開データ 3 つ（Kaggle 15,420 件、Mendeley 1,000 件、
  Roboflow 写真）から、インドの請求 19,020 件、写真 1,500 枚、文書 1,000 件、メール 2,000 通を
  作り、API にオフラインで流した。ただし中身は米国データを移し替えたもの（W159）で、文書は
  テンプレート（W162）。v2 ではモデルステージは動かしていない。
- **English:** "No real insurer data." / "The volume set maps public US data to Indian claims; it tests volume and plumbing, not realism." / "Model stages were not run on the volume set."
- **根拠:** [exceptions-and-limitations.md §4](../exceptions-and-limitations.md)、[README](../../README.md)「Data」、W159、W162

### Q27. ラベルは誰が付けた？

- **回答:** 生成器とAI エージェント。ハンドチェック 14 件も、人ではなくエージェントが書いた
  （W94）。人間によるゴールデンセットの確認は、パイロット前の条件で未達。
- **English:** "The labels were written by the generator or by an AI agent, not by claims experts." / "A human-checked golden set is a pilot-entry criterion we have not met."
- **根拠:** [roadmap.md §2.1](../roadmap.md)、W94

### Q28. 約 10 万件というデータ量の要件は満たしたか？

- **回答:** 一部達成。トップレベルのレコードは 62,560 件、見積明細 62,692 行を含めて数えると
  106,232 件。「レコード」の定義次第と正直に言う。v2 の 5 シナリオのうち、アプリが期待通り
  アラートを上げたのは 4 つ（偽装事故は 0/120）。
- **English:** "Partly met: the count depends on what a record is." / "Four scenarios raised every expected alert; the staged accident raised none."
- **根拠:** [exceptions-and-limitations.md §4](../exceptions-and-limitations.md)、[evidence/datagen-v2/README.md](../../evidence/datagen-v2/README.md)

---

## 7. 設計上のトレードオフ（Design trade-offs）

### Q29. なぜマルチエージェントではなく単一エージェントなのか？

- **回答:** コパイロットは、呼び出したユーザーの権限で動く 6 ツールの単一エージェント。理由は
  監査しやすさ、テストしやすさ、モデルなしでも仕事が続くこと。ステージは 1 プロセス内の論理的な
  役割。マルチエージェントは要件 2 で、設計のみ。測って良くなると示せたときだけ分ける。
- **English:** "One agent with six tools, each run as the calling user." / "Auditability and testability over orchestration." / "Separate agents only if measured better; none was measured."
- **根拠:** [architecture.md §8](../architecture.md)、[scope-matrix.md §5](../scope-matrix.md)、[ADR-075](../adr/ADR-075-copilot-contract.md)

### Q30. ゲートウェイ 1 つに集約するのはボトルネック・単一障害点では？

- **回答:** 意図的な選択。モデル SDK を import してよいのは 1 モジュールだけで、全プロンプト・
  応答・埋め込み入力を検査し、疑わしければ保留する（fail closed）。代償は誤検知による保留で、
  人に仕事が回ること（W37、W87）。v2 データで全件保留になったのがその例（W173）。
  性能面のボトルネックはゲートウェイではなく、同期実行のスレッド（Q10）。
- **English:** "One exit, checked every time, failing closed." / "The price is false-positive holds that send work to people."
- **根拠:** [architecture.md §2, §8](../architecture.md)、[ADR-003](../adr/ADR-003-llm-gateway-boundary.md)、W37、W87

### Q31. なぜ Streamlit？ 本番に耐えるのか？

- **回答:** 本番 UI ではない。1 週間で全画面を出すための薄いクライアントで、全画面が HTTP API を
  呼ぶ。認可は API 側で毎リクエスト判断するので、UI を差し替えても制御は変わらない。本番は
  React と SSO（W101、W100）。
- **English:** "The workbench is a thin client; every decision is made in the API." / "Replacing the UI changes no control."
- **根拠:** [ADR-097](../adr/ADR-097-workbench-thin-client-and-demo-identity.md)、[scope-matrix.md §4](../scope-matrix.md)（Adjuster workbench 行）

### Q32. なぜ PostgreSQL + pgvector？ 専用のベクトル DB ではないのか？

- **回答:** 守るデータベースを 1 つにするため。ベクトルはトークン化済みチャンクから作り、
  埋め込みはローカル（fastembed bge-small）なので外部に出ない。デモと高速テストは SQLite、CI は
  PostgreSQL 16 で同じスイートを流す。検索品質は**測っていない**（W41）。2 接続での並行性の
  証明もまだ（W2）。
- **English:** "One database to protect, and embeddings stay local." / "Retrieval quality is not measured."
- **根拠:** [ADR-004](../adr/ADR-004-local-ocr-and-embeddings.md)、[ADR-014](../adr/ADR-014-sqlite-fast-loop.md)、[architecture.md §8](../architecture.md)、W41、W2

### Q33. なぜ全ステージで gpt-6-luna？

- **回答:** インドでの国内推論（データレジデンシー）が使えるのが gpt-6-luna の Standard のみで、
  価格も最安。補償推論の強さよりレジデンシーと価格を取った。目標を満たさないステージは unclear に
  なり人に回る。プロトタイプは標準 API で、ゼロデータ保持のレジデンシー契約ではない（W155）。
- **English:** "In-country inference and low price over reasoning strength." / "A stage that misses stays 'unclear' and goes to a person."
- **根拠:** [ADR-010](../adr/ADR-010-llm-gpt-6-luna.md)、[business-case.md §2.5](../business-case.md)、W155

---

## 8. 次にやること（What next）

### Q34. あと 1 か月あったら何をする？

- **回答:** 順番に: (1) 実写真に残ったプレート漏洩の解消（ADR-137 の修正後も小さいプレート 2 枚、W199。インドのプレートでの計測、W175）（赤線 1）、(2) ジョブキューでハングと
  コパイロット遅延を解消（W113、W139）、(3) 請求の専門家によるラベルで実データに近いセットを評価、
  (4) 20 件のタイムスタディで「分」を測る（W117）。ビジネスケースはこの 1 つの数字で決まる。
  並行して、保険会社の契約管理システムとの連携（請求者の本人確認、ADR-140、W211）に着手する。
  連携は相手の IT 部門次第で最も時間がかかり、パイロット前の条件だから。
- **English:** "First, close the red-line-one gap on real photos." / "Then the job queue, because it fixes both the hang and the copilot latency." / "Then measure minutes saved: the business case hinges on that one number."
- **根拠:** [roadmap.md §2, §3](../roadmap.md)、W113、W117、W139、W211、[ADR-140](../adr/ADR-140-claimant-identity-against-policy-admin.md)

### Q35. パイロットに進めるか？

- **回答:** 今日の時点では**進めない。** パイロット前の条件（実データでの評価、実写真での
  マスキング、SSO、請求者の本人確認（契約管理システムとの照合、W211）、DPDP、バックアップと復旧）は未達。進めるのは 6〜8 週のシャドーモードで、
  出力は顧客にも支払にも届かない。出口条件は数値で定義済み。
- **English:** "Not today, and we say so." / "A shadow pilot: nothing the system produces reaches a claimant or a payment." / "The exit criteria are numbers, not opinions."
- **根拠:** [roadmap.md §2, §3.2](../roadmap.md)、[risk-register.md](../risk-register.md)（R1、R12、R18、R22、R26）
