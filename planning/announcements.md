# セッション外で追う発表

セッションには出ないが、帰国後の報告で紹介したり、PoCに入れたりする候補を記録する。出典は公式の発表ページとドキュメント。

| 発表日 | 発表 | 出典 | 使い道 | 次 |
|---|---|---|---|---|
| 2026-11-23 | API security with WAF（GA） | [What's New](https://aws.amazon.com/about-aws/whats-new/2026/11/api-security-with-waf/) | 報告で紹介する。PoCの候補 | 帰国後にPoCを再開するとき、入れるか決める |

## API security with WAF

確認日は2026-11-24。

- 2つの機能で構成される。API Gatewayの新機能API Portalが、トラフィックログと設定からAPIを自動で見つける。ゾンビAPIやシャドーAPI、WAFが付いていないAPIも指摘する。
- もう1つはAWS WAFのAPI Securityマネージドルールグループで、次の3種類の攻撃を防ぐ。
  - BOLA（他人のデータをIDの書き換えで読む攻撃）
  - 認証の不備を突く攻撃とクレデンシャルスタッフィング
  - APIの偵察と列挙
- 対象はAPI GatewayのREST API、ALB、CloudFront。AppSync、Amplify、Cognito、App Runner、AgentCore Gateway、HTTP API、WebSocket APIは対象外。
- API Portalは1アカウントでも使える。Organizationsが要るのは、全アカウントをまとめて調べるときだけ。CloudFront上のAPIはus-east-1でしか検出されない。
- ルールはカウントモードで試せる。振る舞いで見る検知は、約1日分のトラフィックで基準を作り、1〜2週間で精度が上がる。JWTを見るルールはすぐ効く。
- 料金は、ルールグループが評価したリクエストの数に応じて追加でかかる。API Portalも、APIの検出に料金がかかる。単価は、発表ページとドキュメントのどちらにも書かれていない。料金ページはまだ確認していない。
- 出典は[WAFのドキュメント](https://docs.aws.amazon.com/waf/latest/developerguide/waf-api-security.html)と[API Portalのドキュメント](https://docs.aws.amazon.com/apigateway/latest/developerguide/apiportal.html)。

PoC案（未承認）: stgのAPIをAPI Portalで検出し、WAFのルールをカウントモードで1〜2週間入れる。何が見つかったかを報告に載せる。stgのAPIが対象のリソース（API GatewayのREST API、ALB、CloudFront）に載っているかは、PoCを再開するときに確かめる。
