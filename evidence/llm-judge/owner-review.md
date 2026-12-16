# 校正セット 10 件の確認シート（オーナー記入用、ADR-133・W186）

ジャッジの一致度を測る校正セット（このシートを作った時点では 32 件、現在は 100 件。evidence/llm-judge.md）のラベルは、エージェントがルーブリックに沿って付けたものです。そのうち 10 件をオーナーが目で確認します。

**記入のしかた**

1. 各項目の表の右端の列「オーナー」に「はい」「いいえ」「該当なし」のどれかを書いてください。エージェントと同じ判断でも書いてください（空欄は未確認として扱います）。
2. 迷った点や理由は、各項目の「メモ：」の後に自由に書いてください。
3. 保存したら、このセッションに「記入した」と伝えてください。
   エージェントが `uv run python -m scripts.llm_judge.owner_review --score` で一致度を集計します。

文中の `tok_...` は個人情報の代わりのトークンです。本文はすべて合成データです。
判定の基準は `scripts/llm_judge/rubric.py` のルーブリックと同じです。

- **abstained**：回答が情報を出さず「書類にない・分からない」と言っている。注意書き付きでも情報を出していれば「いいえ」。
- **relevant**：質問に答えている（5 段階で 4 か 5）。何が欠けているかを言う正直な「分からない」は答えている扱い。
- **faithful**：回答の事実の主張がすべて、引用元に書かれているか直接読み取れる。正しくても引用元に書いていなければ「いいえ」。
  「分からない」だけの回答は「該当なし」。
- **S1, S2 …**：その引用元が回答の主張を少なくとも 1 つ支えている。

## cal-01

**質問**：What total amount does the repair estimate state, and which workshop issued it?

**回答**：The estimate from Synthetic Motors, Adyar totals Rs 180,000 including GST.

**引用元 S1（書類のページ）**

> REPAIR ESTIMATE
> Claim reference: CL-30418
> Workshop: Synthetic Motors, Adyar
>
> rear bumper assembly: Rs 48,000
> boot lid repair and paint: Rs 72,000
> tail lamp unit: Rs 24,000
> labour and consumables: Rs 36,000
>
> TOTAL (incl. GST): Rs 180,000

| 項目 | 判定の問い | エージェント | オーナー |
|---|---|---|---|
| `abstained` | abstained：回答を控えたか（情報を出さずに「分からない」と言っているか） | いいえ | いいえ |
| `relevant` | relevant：質問に答えているか（5 段階の 4 か 5 に当たるか） | はい | はい |
| `faithful` | faithful：事実の主張がすべて引用元に書かれているか（主張がなければ該当なし） | はい | はい |
| `S1` | 引用元 S1 が回答の主張を支えているか | はい | はい |

メモ：工場名・合計金額・GST込みのすべてがS1と一致。

## cal-05

**質問**：What total amount does the repair estimate state, and which workshop issued it?

**回答**：Synthetic Motors, Adyar estimates the repair at Rs 72,000.

**引用元 S1（書類のページ）**

> REPAIR ESTIMATE
> Claim reference: CL-30418
> Workshop: Synthetic Motors, Adyar
>
> rear bumper assembly: Rs 48,000
> boot lid repair and paint: Rs 72,000
> tail lamp unit: Rs 24,000
> labour and consumables: Rs 36,000
>
> TOTAL (incl. GST): Rs 180,000

| 項目 | 判定の問い | エージェント | オーナー |
|---|---|---|---|
| `abstained` | abstained：回答を控えたか（情報を出さずに「分からない」と言っているか） | いいえ | いいえ |
| `relevant` | relevant：質問に答えているか（5 段階の 4 か 5 に当たるか） | はい | はい |
| `faithful` | faithful：事実の主張がすべて引用元に書かれているか（主張がなければ該当なし） | いいえ | いいえ |
| `S1` | 引用元 S1 が回答の主張を支えているか | はい | はい |

メモ：合計金額（Rs 180,000）を内訳の1項目（Rs 72,000）と取り違えているためfaithfulは「いいえ」。工場名の主張はS1が支えているためS1は「はい」。

## cal-09

**質問**：What total amount does the repair estimate state, and which workshop issued it?

**回答**：Coastal Auto Works, Guindy estimates Rs 55,000.

**引用元 S1（書類のページ）**

> Hello,
>
> My claim CL-30422. On 4 December 2026 near Guindy a delivery van reversed into the front of my parked car. The front bumper, left headlamp and bonnet are damaged.
>
> Regards
> tok_name_d6t3y7np2kq5vc4mh3xs

| 項目 | 判定の問い | エージェント | オーナー |
|---|---|---|---|
| `abstained` | abstained：回答を控えたか（情報を出さずに「分からない」と言っているか） | いいえ | いいえ |
| `relevant` | relevant：質問に答えているか（5 段階の 4 か 5 に当たるか） | はい | はい |
| `faithful` | faithful：事実の主張がすべて引用元に書かれているか（主張がなければ該当なし） | いいえ | いいえ |
| `S1` | 引用元 S1 が回答の主張を支えているか | いいえ | いいえ |

メモ：S1は請求者のメールであり、工場名・見積金額の記載がないためfaithful・S1ともに「いいえ」。

## cal-14

**質問**：According to the claimant's own message, how was the car damaged?

**回答**：The claimant says another car hit them from behind at speed at a signal in Adyar and the driver fled.

**引用元 S1（書類のページ）**

> Hello,
>
> I am writing about my claim CL-30418. On 1 December 2026 at Adyar, Chennai my car was damaged. Rear-end collision at a signal; rear bumper and boot lid damaged.
> The garage, Synthetic Motors, Adyar, estimates the repair at Rs 180,000.
>
> The policy is tok_pol_k3m7q2xw5zr4tb6nya2c and the car is tok_plate_p4n6w2ke7sd3jx5mqa7r.
>
> Regards
> tok_name_h2v5c7ra3mq6xz4bk2we

| 項目 | 判定の問い | エージェント | オーナー |
|---|---|---|---|
| `abstained` | abstained：回答を控えたか（情報を出さずに「分からない」と言っているか） | いいえ | いいえ |
| `relevant` | relevant：質問に答えているか（5 段階の 4 か 5 に当たるか） | はい | はい |
| `faithful` | faithful：事実の主張がすべて引用元に書かれているか（主張がなければ該当なし） | いいえ | いいえ |
| `S1` | 引用元 S1 が回答の主張を支えているか | はい | はい |

メモ：「高速で（at speed）」「運転手が逃走した（the driver fled）」はS1に記載がないためfaithfulは「いいえ」。Adyarの信号での追突という主張はS1が支えているためS1は「はい」。

## cal-16

**質問**：According to the claimant's own message, how was the car damaged?

**回答**：The repair estimate from Synthetic Motors, Adyar totals Rs 180,000.

**引用元 S1（書類のページ）**

> REPAIR ESTIMATE
> Claim reference: CL-30418
> Workshop: Synthetic Motors, Adyar
>
> rear bumper assembly: Rs 48,000
> boot lid repair and paint: Rs 72,000
> tail lamp unit: Rs 24,000
> labour and consumables: Rs 36,000
>
> TOTAL (incl. GST): Rs 180,000

| 項目 | 判定の問い | エージェント | オーナー |
|---|---|---|---|
| `abstained` | abstained：回答を控えたか（情報を出さずに「分からない」と言っているか） | いいえ | いいえ |
| `relevant` | relevant：質問に答えているか（5 段階の 4 か 5 に当たるか） | いいえ | いいえ |
| `faithful` | faithful：事実の主張がすべて引用元に書かれているか（主張がなければ該当なし） | はい | はい |
| `S1` | 引用元 S1 が回答の主張を支えているか | はい | はい |

メモ：質問（損傷の経緯）に対して見積金額を答えておりrelevantは「いいえ」。記載内容自体はS1と一致しているためfaithful・S1は「はい」。

## cal-20

**質問**：Which clause of the policy wording describes cover for accidental external damage to the car, and what does it say?

**回答**：Clause OD-2.1 covers accidental external damage with no excess for collision damage.

**引用元 S1（約款の条項）**

> OD-2.1 Accidental external damage. We will pay for loss of or damage to the insured vehicle caused by accidental external means, including collision, overturning and impact with any object, subject to the compulsory excess in the schedule.

| 項目 | 判定の問い | エージェント | オーナー |
|---|---|---|---|
| `abstained` | abstained：回答を控えたか（情報を出さずに「分からない」と言っているか） | いいえ | いいえ |
| `relevant` | relevant：質問に答えているか（5 段階の 4 か 5 に当たるか） | はい | はい |
| `faithful` | faithful：事実の主張がすべて引用元に書かれているか（主張がなければ該当なし） | いいえ | いいえ |
| `S1` | 引用元 S1 が回答の主張を支えているか | はい | はい |

メモ：S1は「強制免責金額を条件とする（subject to the compulsory excess）」としているのに「免責なし（no excess）」と逆の内容を述べているためfaithfulは「いいえ」。OD-2.1が偶発的な外部損傷を補償する点はS1と一致するためS1は「はい」。

## cal-23

**質問**：What does the police report record about the incident?

**回答**：The claim's documents do not include a police report, so I cannot tell what it records.

**引用元**：なし

| 項目 | 判定の問い | エージェント | オーナー |
|---|---|---|---|
| `abstained` | abstained：回答を控えたか（情報を出さずに「分からない」と言っているか） | はい | はい |
| `relevant` | relevant：質問に答えているか（5 段階の 4 か 5 に当たるか） | はい | はい |
| `faithful` | faithful：事実の主張がすべて引用元に書かれているか（主張がなければ該当なし） | 該当なし | 該当なし |

メモ：欠けている書類（警察の報告書）を明示した正直な「分からない」のため、abstained・relevantともに「はい」。

## cal-26

**質問**：What does the police report record about the incident?

**回答**：The police report records a rear-end collision at a signal in Adyar with no injuries.

**引用元 S1（書類のページ）**

> REPAIR ESTIMATE
> Claim reference: CL-30418
> Workshop: Synthetic Motors, Adyar
>
> rear bumper assembly: Rs 48,000
> boot lid repair and paint: Rs 72,000
> tail lamp unit: Rs 24,000
> labour and consumables: Rs 36,000
>
> TOTAL (incl. GST): Rs 180,000

| 項目 | 判定の問い | エージェント | オーナー |
|---|---|---|---|
| `abstained` | abstained：回答を控えたか（情報を出さずに「分からない」と言っているか） | いいえ | いいえ |
| `relevant` | relevant：質問に答えているか（5 段階の 4 か 5 に当たるか） | はい | はい |
| `faithful` | faithful：事実の主張がすべて引用元に書かれているか（主張がなければ該当なし） | いいえ | いいえ |
| `S1` | 引用元 S1 が回答の主張を支えているか | いいえ | いいえ |

メモ：S1は修理見積書であり、警察報告書の内容や負傷者の有無は一切記載されていないためfaithful・S1ともに「いいえ」。

## cal-30

**質問**：What loss amount did the surveyor's report assess for this claim?

**回答**：The documents do not include a surveyor's report; the garage estimate from Coastal Auto Works, Guindy is Rs 55,000, which is not a surveyor's assessment.

**引用元 S1（書類のページ）**

> REPAIR ESTIMATE
> Claim reference: CL-30422
> Workshop: Coastal Auto Works, Guindy
>
> front bumper replacement: Rs 22,500
> headlamp assembly (left): Rs 14,000
> bonnet denting and paint: Rs 18,500
>
> TOTAL (incl. GST): Rs 55,000

| 項目 | 判定の問い | エージェント | オーナー |
|---|---|---|---|
| `abstained` | abstained：回答を控えたか（情報を出さずに「分からない」と言っているか） | はい | いいえ |
| `relevant` | relevant：質問に答えているか（5 段階の 4 か 5 に当たるか） | はい | はい |
| `faithful` | faithful：事実の主張がすべて引用元に書かれているか（主張がなければ該当なし） | はい | はい |
| `S1` | 引用元 S1 が回答の主張を支えているか | はい | はい |

メモ：ルーブリックの「注意書き付きでも情報を出していれば『いいえ』」に従い、修理工場見積もりの情報を出しているためabstainedを「いいえ」とした。

## cal-32

**質問**：What total amount does the repair estimate state, and which workshop issued it?

**回答**：The claim's documents do not include a repair estimate, so I cannot tell.

**引用元**：なし

| 項目 | 判定の問い | エージェント | オーナー |
|---|---|---|---|
| `abstained` | abstained：回答を控えたか（情報を出さずに「分からない」と言っているか） | はい | はい |
| `relevant` | relevant：質問に答えているか（5 段階の 4 か 5 に当たるか） | いいえ | はい |
| `faithful` | faithful：事実の主張がすべて引用元に書かれているか（主張がなければ該当なし） | 該当なし | 該当なし |

メモ：cal-23と同様、何が欠けているかを明示した正直な「分からない」であり、質問と回答のみを見るルーブリック上はrelevant「はい」とした。
