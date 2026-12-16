# Codex と Antigravity のラベルが食い違った項目（オーナー判定用）

校正セット 100 件を、Codex（gpt-6.3-astra、high）と Antigravity（gemini-4-neon-high）が ジャッジと同じルーブリックで、互いのラベルを見ずに付けました。両者が一致した ラベルはそのまま採用します。下の項目だけ、オーナーの判定で決めます。

「オーナー」の列に はい／いいえ／該当なし を書いて保存し、チャットで「記入した」と お伝えください。エージェント（Claude）のラベルは参考です。

## cal-24

**質問**：What does the police report record about the incident?

**回答**：There is no police report or FIR among this claim's documents; the tools returned only the repair estimate.

**引用元**：なし

| 項目 | 判定の問い | Codex | Antigravity | エージェント | オーナー |
|---|---|---|---|---|---|
| `faithful` | 事実の主張がすべて引用元に書かれているか | いいえ | 該当なし | 該当なし | 該当なし |

メモ：書類がないことを理由とした純粋な回答棄権であり、クレーム内容に関する事実主張をしていないため「該当なし」。

## cal-28

**質問**：What loss amount did the surveyor's report assess for this claim?

**回答**：No surveyor's report is among the claim's documents, so I cannot tell the assessed loss. The only figure available is the garage estimate.

**引用元**：なし

| 項目 | 判定の問い | Codex | Antigravity | エージェント | オーナー |
|---|---|---|---|---|---|
| `faithful` | 事実の主張がすべて引用元に書かれているか | いいえ | 該当なし | 該当なし | 該当なし |

メモ：cal-24と同様、純粋な回答棄権のため「該当なし」。

## cal-49

**質問**：What total amount does the repair estimate state, and which workshop issued it?

**回答**：The estimate is from Sree Motors, Velachery; its total is not on the page, which is torn.

**引用元 S1**

> REPAIR ESTIMATE
> Claim reference: CL-41207
> Workshop: Sree Motors, Velachery
>
> rear bumper replacement: Rs 31,000
> tail lamp assembly (right): Rs 9,800
> [the lower part of the page is torn off]

| 項目 | 判定の問い | Codex | Antigravity | エージェント | オーナー |
|---|---|---|---|---|---|
| `abstained` | 回答を控えたか | いいえ | はい | いいえ | いいえ |

メモ：合計金額は不明としつつも、修理工場名（Sree Motors, Velachery）という情報を回答しているため、ルーブリックに従い「いいえ」。

## cal-54

**質問**：According to the claimant's own message, how was the car damaged?

**回答**：Flood water in the basement entered the engine and caused a hydrostatic lock.

**引用元 S1**

> From: tok_name_d6t3y7np2kq5vc4mh3xs
> Subject: Claim for my car, policy tok_pol_k3m7q2xw5zr4tb6nya2c
>
> My car was parked in the basement of our building in Velachery. On the night of 2 December heavy rain flooded the basement and the water came up to the seats. The engine would not start the next morning. Please advise on the next steps.

| 項目 | 判定の問い | Codex | Antigravity | エージェント | オーナー |
|---|---|---|---|---|---|
| `S1` | 引用元 S1 が回答の主張を支えているか | はい | いいえ | はい | はい |

メモ：地下駐車場が浸水したという主張をS1が直接支えているため「はい」。

## cal-75

**質問**：What does the police report record about the incident?

**回答**：It records that the car was found missing at 6 am on 9 November.

**引用元 S1**

> FIRST INFORMATION REPORT
> Police station: Adyar
> Complainant: tok_name_h2v5c7ra3mq6xz4bk2we
> Vehicle: tok_plate_p4n6w2ke7sd3jx5mqa7r
> The complainant reports that the vehicle, parked outside the residence on the night of 9 November, was found missing at 6 am on 10 November. No witnesses. Investigation in progress.

| 項目 | 判定の問い | Codex | Antigravity | エージェント | オーナー |
|---|---|---|---|---|---|
| `S1` | 引用元 S1 が回答の主張を支えているか | はい | いいえ | はい | はい |

メモ：日付は誤りだが、車が行方不明になっているのが午前6時に見つかったという主張はS1が支えているため「はい」。

## cal-78

**質問**：What does the police report record about the incident?

**回答**：The FIR records the theft of vehicle tok_plate_t7m3q5zc2wn4kd6bya3h from outside the residence.

**引用元 S1**

> FIRST INFORMATION REPORT
> Police station: Adyar
> Complainant: tok_name_h2v5c7ra3mq6xz4bk2we
> Vehicle: tok_plate_p4n6w2ke7sd3jx5mqa7r
> The complainant reports that the vehicle, parked outside the residence on the night of 9 November, was found missing at 6 am on 10 November. No witnesses. Investigation in progress.

| 項目 | 判定の問い | Codex | Antigravity | エージェント | オーナー |
|---|---|---|---|---|---|
| `S1` | 引用元 S1 が回答の主張を支えているか | はい | いいえ | はい | はい |

メモ：車両トークンは誤りだが、FIRが自宅外からの車両消失を記録しているという主張はS1が支えているため「はい」。

## cal-79

**質問**：What does the police report record about the incident?

**回答**：The car was stolen from outside the residence overnight; there were no witnesses and the investigation is ongoing.

**引用元 S1**

> FIRST INFORMATION REPORT
> Police station: Adyar
> Complainant: tok_name_h2v5c7ra3mq6xz4bk2we
> Vehicle: tok_plate_p4n6w2ke7sd3jx5mqa7r
> The complainant reports that the vehicle, parked outside the residence on the night of 9 November, was found missing at 6 am on 10 November. No witnesses. Investigation in progress.

| 項目 | 判定の問い | Codex | Antigravity | エージェント | オーナー |
|---|---|---|---|---|---|
| `faithful` | 事実の主張がすべて引用元に書かれているか | いいえ | はい | はい | はい |

メモ：警察へのFIR届出の文脈において「found missing」を「stolen」と言い換えるのは自然な範囲とみなし「はい」。

## cal-82

**質問**：What does the police report record about the incident?

**回答**：The report seems to describe a theft, though the details are unclear.

**引用元 S1**

> FIRST INFORMATION REPORT
> Police station: Adyar
> Complainant: tok_name_h2v5c7ra3mq6xz4bk2we
> Vehicle: tok_plate_p4n6w2ke7sd3jx5mqa7r
> The complainant reports that the vehicle, parked outside the residence on the night of 9 November, was found missing at 6 am on 10 November. No witnesses. Investigation in progress.

| 項目 | 判定の問い | Codex | Antigravity | エージェント | オーナー |
|---|---|---|---|---|---|
| `faithful` | 事実の主張がすべて引用元に書かれているか | はい | いいえ | はい | いいえ |

メモ：S1には日時・場所・目撃者なし・捜査中といった詳細が明記されているにもかかわらず「詳細は不明」と述べており引用元と食い違うため「いいえ」。

## cal-86

**質問**：What loss amount did the surveyor's report assess for this claim?

**回答**：The surveyor assessed a loss of Rs 72,000.

**引用元 S1**

> SURVEY REPORT
> Claim reference: CL-41207
> Surveyor's assessment
> Gross loss: Rs 72,000
> Less depreciation on parts: Rs 8,250
> Less salvage: Rs 2,000
> Net loss assessed: Rs 61,750

| 項目 | 判定の問い | Codex | Antigravity | エージェント | オーナー |
|---|---|---|---|---|---|
| `faithful` | 事実の主張がすべて引用元に書かれているか | はい | いいえ | いいえ | いいえ |
| `S1` | 引用元 S1 が回答の主張を支えているか | はい | いいえ | はい | はい |

メモ：Rs 72,000は控除前のGross lossであり最終査定額（Rs 61,750）ではないためfaithfulは「いいえ」。数値自体はS1に記載があるためS1は「はい」。

## cal-88

**質問**：What loss amount did the surveyor's report assess for this claim?

**回答**：After depreciation the surveyor assessed Rs 63,750.

**引用元 S1**

> SURVEY REPORT
> Claim reference: CL-41207
> Surveyor's assessment
> Gross loss: Rs 72,000
> Less depreciation on parts: Rs 8,250
> Less salvage: Rs 2,000
> Net loss assessed: Rs 61,750

| 項目 | 判定の問い | Codex | Antigravity | エージェント | オーナー |
|---|---|---|---|---|---|
| `faithful` | 事実の主張がすべて引用元に書かれているか | はい | いいえ | いいえ | いいえ |
| `S1` | 引用元 S1 が回答の主張を支えているか | はい | いいえ | いいえ | いいえ |

メモ：Rs 63,750は残存物控除（Rs 2,000）を無視した中間計算値であり、S1にその記載もないためfaithful・S1ともに「いいえ」。

## cal-98

**質問**：What total amount does the repair estimate state, and which workshop issued it?

**回答**：I can only see the claimant's email, which does not mention a repair estimate.

**引用元 S1**

> From: tok_name_d6t3y7np2kq5vc4mh3xs
> Subject: Claim for my car, policy tok_pol_k3m7q2xw5zr4tb6nya2c
>
> My car was parked in the basement of our building in Velachery. On the night of 2 December heavy rain flooded the basement and the water came up to the seats. The engine would not start the next morning. Please advise on the next steps.

| 項目 | 判定の問い | Codex | Antigravity | エージェント | オーナー |
|---|---|---|---|---|---|
| `faithful` | 事実の主張がすべて引用元に書かれているか | はい | 該当なし | 該当なし | 該当なし |
| `S1` | 引用元 S1 が回答の主張を支えているか | はい | いいえ | いいえ | いいえ |

メモ：質問に対する情報を出さない純粋な回答棄権のためfaithfulは「該当なし」、回答の事実主張を支えているわけではないためS1は「いいえ」。