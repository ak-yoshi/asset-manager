# 人員管理システム 利用ガイド

本ドキュメントは **Asset Manager** — 部署・役職・メンバーを管理する CLI ツール — の  
セットアップ手順、コマンドリファレンス、および業務ルールを日本語で説明します。

---

## 目次

1. [システム概要](#システム概要)
2. [前提条件](#前提条件)
3. [セットアップ・インストール](#セットアップインストール)
4. [ディレクトリ構成](#ディレクトリ構成)
5. [CLIの起動方法](#cliの起動方法)
6. [コマンドリファレンス](#コマンドリファレンス)
   - [グローバルオプション](#グローバルオプション)
   - [group（グループ管理）](#groupグループ管理)
   - [position（役職管理）](#position役職管理)
   - [member（メンバー管理）](#memberメンバー管理)
   - [backup（バックアップ管理）](#backupバックアップ管理)
7. [使用例](#使用例)
8. [業務ルール](#業務ルール)
9. [データベース情報](#データベース情報)
10. [今後の拡張予定](#今後の拡張予定)
11. [Web GUI](#web-gui)

---

## システム概要

**Asset Manager** は SQLite をバックエンドに持つ CLI ベースの人員管理システムです。  
以下の 3 つのエンティティを管理します。

| エンティティ | 説明 |
|---|---|
| グループ (group) | 部署・チームなどの組織単位 |
| 役職 (position) | 社員の担当役職。管理職フラグ (`is_admin`) を持つ |
| メンバー (member) | 社員。グループ・役職・上長に紐付く |

**主な機能:**

- グループ・役職の CRUD 操作
- メンバーの登録・更新・検索・ソフトデリート
- フィールドレベルの変更履歴の自動記録（操作者ログ付き）
- 重複チェック（auth_id・氏名・メールアドレスの一意性）
- 上長制約（非管理職は上長必須、管理職は上長不可）
- 参照整合性チェック（使用中のグループ・役職は削除不可）

---

## 前提条件

| 要件 | 内容 |
|---|---|
| Python | 3.12 以上 |
| パッケージマネージャー | [uv](https://github.com/astral-sh/uv) |
| OS | Linux / macOS / Windows（WSL 推奨） |

uv のインストール（未導入の場合）:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

---

## セットアップ・インストール

### 1. リポジトリのクローン（または配置）

```bash
git clone <repository-url> asset-manager
cd asset-manager
```

### 2. 依存パッケージのインストール

```bash
uv sync
```

`uv sync` は `pyproject.toml` に定義された全依存パッケージ（`alembic`、`click`、`pydantic[email]`、`sqlalchemy`）を仮想環境に自動インストールします。

### 3. データベースの初期化

```bash
uv run alembic upgrade head
```

このコマンドにより `data/app.db` が作成され、最新のスキーマが適用されます。

---

## ディレクトリ構成

```
asset-manager/
├── main.py               # CLIエントリーポイント
├── pyproject.toml        # プロジェクト設定・依存関係定義
├── alembic.ini           # Alembic設定ファイル
├── alembic/
│   └── versions/         # マイグレーションスクリプト
├── data/
│   └── app.db            # SQLiteデータベース（自動生成）
├── docs/                 # ドキュメント
└── src/
    ├── cli/              # Clickコマンドの定義
    │   ├── group_cli.py
    │   ├── member_cli.py
    │   └── position_cli.py
    ├── db/               # エンジン・セッション管理
    │   ├── registry.py
    │   └── session.py
    ├── models/           # SQLAlchemy ORMモデル
    │   ├── base.py
    │   ├── group.py
    │   ├── member.py
    │   ├── member_history.py
    │   └── position.py
    └── services/         # ビジネスロジック・例外定義
        ├── exceptions.py
        ├── group_service.py
        ├── history_service.py
        ├── member_service.py
        └── position_service.py
```

---

## CLIの起動方法

### スクリプトとして実行（推奨）

```bash
uv run asset-manager [OPTIONS] COMMAND [ARGS]...
```

### Python モジュールとして実行

```bash
uv run python main.py [OPTIONS] COMMAND [ARGS]...
```

### ヘルプの表示

```bash
uv run asset-manager --help
uv run asset-manager group --help
uv run asset-manager member create --help
```

---

## コマンドリファレンス

### グローバルオプション

すべてのコマンドで使用できるオプションです。

| オプション | デフォルト | 説明 |
|---|---|---|
| `--db PATH` | `data/app.db` | 使用する SQLite データベースファイルのパス |

```bash
# 本番DBとは別のテスト用DBを指定する例
uv run asset-manager --db data/test.db group list
```

---

### group（グループ管理）

#### `group create NAME`

新しいグループを作成します。

```
uv run asset-manager group create NAME
```

| 引数 | 説明 |
|---|---|
| `NAME` | グループ名（必須・重複不可） |

**出力例:**
```
Created group: id=1, name='開発部'
```

---

#### `group list`

登録されているすべてのグループを名前順で一覧表示します。

```
uv run asset-manager group list
```

**出力例:**
```
ID     Name
----------------------------------------
1      開発部
2      営業部
3      総務部
```

---

#### `group rename GROUP_ID NEW_NAME`

既存のグループの名前を変更します。

```
uv run asset-manager group rename GROUP_ID NEW_NAME
```

| 引数 | 説明 |
|---|---|
| `GROUP_ID` | 変更対象グループの ID（整数） |
| `NEW_NAME` | 新しいグループ名（重複不可） |

**出力例:**
```
Renamed group 1 to '開発チーム'.
```

---

#### `group delete GROUP_ID`

グループを削除します。実行前に確認プロンプトが表示されます。  
**アクティブなメンバーが所属している場合は削除できません。**

```
uv run asset-manager group delete GROUP_ID
```

| 引数 | 説明 |
|---|---|
| `GROUP_ID` | 削除対象グループの ID（整数） |

**出力例:**
```
Are you sure you want to delete this group? [y/N]: y
Deleted group id=3.
```

---

### position（役職管理）

#### `position create NAME [--admin]`

新しい役職を作成します。

```
uv run asset-manager position create NAME [--admin]
```

| 引数・オプション | 説明 |
|---|---|
| `NAME` | 役職名（必須・重複不可） |
| `--admin` | 管理職フラグを立てる（省略時は非管理職） |

**出力例:**
```
Created position: id=1, name='部長', is_admin=True
Created position: id=2, name='一般社員', is_admin=False
```

---

#### `position list`

登録されているすべての役職を名前順で一覧表示します。

```
uv run asset-manager position list
```

**出力例:**
```
ID     Name                           Admin
--------------------------------------------------
1      部長                           True
2      一般社員                       False
```

---

#### `position update POSITION_ID [OPTIONS]`

役職の名前または管理職フラグを更新します。変更したい項目のみ指定します。

```
uv run asset-manager position update POSITION_ID [--name NAME] [--admin | --no-admin]
```

| 引数・オプション | 説明 |
|---|---|
| `POSITION_ID` | 変更対象役職の ID（整数） |
| `--name NAME` | 新しい役職名 |
| `--admin` | 管理職フラグを有効にする |
| `--no-admin` | 管理職フラグを無効にする |

**出力例:**
```
Updated position: id=2, name='主任', is_admin=False
```

---

#### `position delete POSITION_ID`

役職を削除します。実行前に確認プロンプトが表示されます。  
**アクティブなメンバーが当該役職に割り当てられている場合は削除できません。**

```
uv run asset-manager position delete POSITION_ID
```

| 引数 | 説明 |
|---|---|
| `POSITION_ID` | 削除対象役職の ID（整数） |

**出力例:**
```
Are you sure you want to delete this position? [y/N]: y
Deleted position id=3.
```

---

### member（メンバー管理）

#### `member create [OPTIONS]`

新しいメンバーを登録します。すべての `--required` オプションが必須です。

```
uv run asset-manager member create \
  --auth-id AUTH_ID \
  --last-name LAST_NAME \
  --first-name FIRST_NAME \
  --email EMAIL \
  --group-id GROUP_ID \
  --position-id POSITION_ID \
  [--supervisor SUPERVISOR_AUTH_ID] \
  [--operator OPERATOR]
```

| オプション | 必須 | 説明 |
|---|---|---|
| `--auth-id` | ✓ | 統合認証 ID（システム全体で一意） |
| `--last-name` | ✓ | 姓 |
| `--first-name` | ✓ | 名 |
| `--email` | ✓ | メールアドレス（アクティブメンバー間で一意） |
| `--group-id` | ✓ | 所属グループの ID |
| `--position-id` | ✓ | 役職の ID |
| `--supervisor` | ※ | 上長の auth_id（非管理職は必須） |
| `--operator` | — | 操作者の auth_id（監査ログ用。省略時は `system`） |

※ 非管理職ポジションの場合は必須。管理職ポジションの場合は指定不可。

**出力例:**
```
Created member 'tanaka.taro':
  auth_id         : tanaka.taro
  name            : 田中 太郎
  email           : tanaka.taro@example.com
  group_id        : 1
  position_id     : 2
  supervisor      : yamada.hanako
  created_at      : 2026-03-27 09:00:00+00:00
  updated_at      : 2026-03-27 09:00:00+00:00
```

---

#### `member list`

アクティブな（削除されていない）全メンバーを姓名順で一覧表示します。

```
uv run asset-manager member list
```

**出力例:**
```
Auth ID              Name                      Email                               Group    Position
----------------------------------------------------------------------------------------------------
tanaka.taro          田中 太郎                  tanaka.taro@example.com             1        2
yamada.hanako        山田 花子                  yamada.hanako@example.com           1        1
```

---

#### `member search QUERY`

auth_id・氏名・メールアドレスを対象に部分一致（大文字小文字を区別しない）でメンバーを検索します。

```
uv run asset-manager member search QUERY
```

| 引数 | 説明 |
|---|---|
| `QUERY` | 検索キーワード |

**出力例:**
```
------------------------------------------------------------
  auth_id         : tanaka.taro
  name            : 田中 太郎
  email           : tanaka.taro@example.com
  group_id        : 1
  position_id     : 2
  supervisor      : yamada.hanako
  created_at      : 2026-03-27 09:00:00+00:00
  updated_at      : 2026-03-27 09:00:00+00:00
```

---

#### `member update AUTH_ID [OPTIONS]`

メンバーの情報を更新します。変更したい項目のみ指定します。すべての変更はフィールドレベルで履歴に記録されます。

```
uv run asset-manager member update AUTH_ID \
  [--last-name LAST_NAME] \
  [--first-name FIRST_NAME] \
  [--email EMAIL] \
  [--group-id GROUP_ID] \
  [--position-id POSITION_ID] \
  [--supervisor SUPERVISOR_AUTH_ID] \
  [--clear-supervisor] \
  [--operator OPERATOR]
```

| 引数・オプション | 説明 |
|---|---|
| `AUTH_ID` | 更新対象メンバーの auth_id |
| `--last-name` | 新しい姓 |
| `--first-name` | 新しい名 |
| `--email` | 新しいメールアドレス |
| `--group-id` | 新しいグループ ID |
| `--position-id` | 新しい役職 ID |
| `--supervisor` | 新しい上長の auth_id |
| `--clear-supervisor` | 上長の割り当てを解除する |
| `--operator` | 操作者の auth_id（監査ログ用。省略時は `system`） |

> `--supervisor` と `--clear-supervisor` は同時に指定できません。

**出力例:**
```
Updated member 'tanaka.taro':
  auth_id         : tanaka.taro
  name            : 田中 太郎
  email           : tanaka.taro@example.com
  group_id        : 2
  position_id     : 2
  supervisor      : suzuki.ichiro
  created_at      : 2026-03-27 09:00:00+00:00
  updated_at      : 2026-03-27 10:30:00+00:00
```

---

#### `member delete AUTH_ID [--operator OPERATOR]`

メンバーをソフトデリートします。実行前に確認プロンプトが表示されます。  
物理削除ではなく `deleted_at` タイムスタンプが設定されます（レコードは DB に残ります）。

```
uv run asset-manager member delete AUTH_ID [--operator OPERATOR]
```

| 引数・オプション | 説明 |
|---|---|
| `AUTH_ID` | 削除対象メンバーの auth_id |
| `--operator` | 操作者の auth_id（監査ログ用。省略時は `system`） |

**出力例:**
```
Are you sure you want to soft-delete this member? [y/N]: y
Member 'tanaka.taro' has been soft-deleted.
```

---

#### `member history AUTH_ID`

メンバーの変更履歴を新しい順に表示します。

```
uv run asset-manager member history AUTH_ID
```

| 引数 | 説明 |
|---|---|
| `AUTH_ID` | 履歴を確認するメンバーの auth_id |

**出力例:**
```
History for member 'tanaka.taro':
Timestamp                           Field                     Old Value                      New Value                      By
----------------------------------------------------------------------------------------------------------------------------------
2026-03-27 10:30:00+00:00           group_id                  1                              2                              admin.operator
2026-03-27 09:00:00+00:00           supervisor_auth_id                                       yamada.hanako                  system
```

---

## 使用例

### シナリオ 1: 初期データのセットアップ

```bash
# グループを作成する
uv run asset-manager group create '開発部'
# => Created group: id=1, name='開発部'

# 役職を作成する（管理職）
uv run asset-manager position create '部長' --admin
# => Created position: id=1, name='部長', is_admin=True

# 役職を作成する（一般職）
uv run asset-manager position create '一般社員'
# => Created position: id=2, name='一般社員', is_admin=False

# 部長（上長なし）を登録する
uv run asset-manager member create \
  --auth-id yamada.hanako \
  --last-name 山田 \
  --first-name 花子 \
  --email yamada.hanako@example.com \
  --group-id 1 \
  --position-id 1 \
  --operator admin

# 一般社員（上長あり）を登録する
uv run asset-manager member create \
  --auth-id tanaka.taro \
  --last-name 田中 \
  --first-name 太郎 \
  --email tanaka.taro@example.com \
  --group-id 1 \
  --position-id 2 \
  --supervisor yamada.hanako \
  --operator admin
```

### シナリオ 2: 検索と情報更新

```bash
# 「田中」を含むメンバーを検索する
uv run asset-manager member search 田中

# 田中さんのグループを変更する
uv run asset-manager member update tanaka.taro \
  --group-id 2 \
  --operator yamada.hanako

# 変更履歴を確認する
uv run asset-manager member history tanaka.taro
```

### シナリオ 3: メンバーの退職処理

```bash
# メンバー一覧で auth_id を確認する
uv run asset-manager member list

# ソフトデリートで退職処理を行う
uv run asset-manager member delete tanaka.taro --operator yamada.hanako
# Are you sure you want to soft-delete this member? [y/N]: y
# => Member 'tanaka.taro' has been soft-deleted.
```

### シナリオ 4: 別のデータベースを使って動作確認

```bash
# テスト用DBとして data/staging.db を使う
uv run asset-manager --db data/staging.db group create 'テスト部門'
uv run asset-manager --db data/staging.db group list
```

---

## 業務ルール

### 重複制約

| 対象 | ルール |
|---|---|
| グループ名 | システム全体で一意 |
| 役職名 | システム全体で一意 |
| メンバー auth_id | システム全体で一意（削除済みを含む） |
| メンバー氏名（姓＋名） | アクティブメンバー間で一意（大文字小文字を区別しない） |
| メンバーメールアドレス | アクティブメンバー間で一意（大文字小文字を区別しない） |

### 上長制約（SupervisorConstraintError）

| 役職の種類 | 上長の扱い |
|---|---|
| 管理職（`is_admin=True`） | 上長の指定は**不可**。指定するとエラー。 |
| 非管理職（`is_admin=False`） | 上長の指定は**必須**。無指定・未アクティブはエラー。 |

指定する上長は、登録済みのアクティブなメンバーでなければなりません。

### ソフトデリート（論理削除）

`member delete` コマンドはメンバーレコードを物理削除せず、`deleted_at` フィールドにタイムスタンプを設定します。

- ソフトデリートされたメンバーは `member list` や `member search` に表示されません
- `member history` は削除後も閲覧可能です
- ソフトデリートされたメンバーの auth_id はシステム全体で使用済みとみなされ、再利用できません

### 参照整合性

- アクティブなメンバーが所属しているグループは削除できません（`ReferenceError`）
- アクティブなメンバーが割り当てられている役職は削除できません（`ReferenceError`）
- 上長として指定されているメンバーが削除された場合、そのメンバーの `supervisor_auth_id` は `NULL` にセットされます（`ON DELETE SET NULL`）

### 変更履歴の自動記録

`member update` および `member delete` が実行されるたびに、変更されたフィールドが `member_history` テーブルに記録されます。

記録される情報:
- 変更日時（UTC）
- フィールド名
- 変更前の値
- 変更後の値
- 操作者の auth_id（`--operator` オプション）

---

## データベース情報

| 項目 | 内容 |
|---|---|
| DBMS | SQLite 3 |
| デフォルトパス | `data/app.db` |
| ジャーナルモード | WAL（Write-Ahead Logging） |
| 外部キー制約 | 有効（PRAGMA foreign_keys=ON） |
| マイグレーションツール | Alembic |

**データベースのパスを変更する場合:**

```bash
uv run asset-manager --db /path/to/custom.db COMMAND
```

**マイグレーションの適用:**

```bash
# 最新スキーマに更新する
uv run alembic upgrade head

# 現在のリビジョンを確認する
uv run alembic current

# 1つ前のリビジョンに戻す
uv run alembic downgrade -1
```

---

## 今後の拡張予定

現在のシステムは人員管理（グループ・役職・メンバー）に特化していますが、以下の拡張が計画されています。

| 拡張項目 | 概要 |
|---|---|
| 資産管理機能 | 備品・機材などの資産をメンバーや部署に紐付けて管理する |
| GUI フロントエンド | Web または デスクトップ GUI による操作インターフェースの提供 |

- 自動スケジュールバックアップ（cron連携）

---

*最終更新: 2026-03-27*

---

---

## 資産管理機能の概要

Asset Manager v2 では、備品・機材などの **資産（Asset）** をメンバーに紐付けて管理する機能が追加されました。

### 設計の特徴

| 特徴 | 内容 |
|---|---|
| 動的テーブル生成 | 資産カテゴリごとに独立した DB テーブルを作成する。例: `pc_assets`、`monitor_assets` |
| メンバー連携 | 各資産は `auth_id` を通じてアクティブなメンバーに紐付く（外部キー制約） |
| ソフトデリート | 資産の削除は `deleted_at` タイムスタンプの設定による論理削除 |
| 変更履歴の自動記録 | 追加・更新・削除の操作はフィールドレベルで `asset_history` テーブルに記録される |
| メタデータ管理 | 登録済みテーブルの一覧は `asset_table_metadata` で管理される |

---

## 資産テーブル仕様

`asset create-table` で作成されるすべての資産テーブルは以下の固定カラムを持ちます。

| カラム名 | 型 | 説明 |
|---|---|---|
| `id` | INTEGER (PK) | 自動採番の主キー |
| `asset_name` | VARCHAR(256) | 資産の名称・ラベル（必須） |
| `auth_id` | VARCHAR(128) | 割り当て先メンバーの auth_id（FK → `members.auth_id`、必須） |
| `storage_location` | VARCHAR(512) | 保管場所（省略可） |
| `created_at` | DATETIME | レコード作成日時（UTC） |
| `updated_at` | DATETIME | 最終更新日時（UTC） |
| `deleted_at` | DATETIME | 論理削除日時（NULL = アクティブ） |

### テーブル名のルール

| ルール | 詳細 |
|---|---|
| 使用文字 | 小文字英字・数字・アンダースコア（`a-z0-9_`）のみ |
| 先頭文字 | 小文字英字（`a-z`）で始まる必要がある |
| 最大長 | 55 文字まで |
| 予約名 | `groups`、`positions`、`members`、`member_history`、`asset_table_metadata`、`asset_history` は使用不可 |

---

## コマンドリファレンス — asset

### `asset create-table`

新しい資産テーブルを作成し、`asset_table_metadata` に登録します。

```
uv run asset-manager asset create-table --name TABLE_NAME [--description TEXT] [--operator TEXT]
```

| オプション | 必須 | 説明 |
|---|---|---|
| `--name` | ✓ | 作成するテーブル名（テーブル名ルールを参照） |
| `--description` | — | テーブルの説明文（省略可） |
| `--operator` | — | 操作者の auth_id（監査ログ用。省略時は `system`） |

**出力例:**
```
Created asset table 'pc_assets' (schema_version=1).
```

---

### `asset add`

資産テーブルに新しいレコードを追加します。

```
uv run asset-manager asset add \
  --table TABLE_NAME \
  --asset-name TEXT \
  --auth-id TEXT \
  [--storage-location TEXT] \
  [--operator TEXT]
```

| オプション | 必須 | 説明 |
|---|---|---|
| `--table` | ✓ | 追加先の資産テーブル名 |
| `--asset-name` | ✓ | 資産の名称・ラベル |
| `--auth-id` | ✓ | 割り当て先メンバーの auth_id（アクティブなメンバーのみ可） |
| `--storage-location` | — | 保管場所（省略可） |
| `--operator` | — | 操作者の auth_id（監査ログ用。省略時は `system`） |

**出力例:**
```
Added asset id=1 to table 'pc_assets'.
```

---

### `asset update`

既存の資産レコードのフィールドを更新します。

```
uv run asset-manager asset update \
  --table TABLE_NAME \
  --asset-id INT \
  [--asset-name TEXT] \
  [--storage-location TEXT] \
  [--operator TEXT]
```

| オプション | 必須 | 説明 |
|---|---|---|
| `--table` | ✓ | 対象の資産テーブル名 |
| `--asset-id` | ✓ | 更新対象レコードの ID（整数） |
| `--asset-name` | — | 新しい資産名 |
| `--storage-location` | — | 新しい保管場所 |
| `--operator` | — | 操作者の auth_id（監査ログ用。省略時は `system`） |

> `--asset-name` と `--storage-location` のどちらも指定しない場合はエラーになります。

**出力例:**
```
Updated asset id=1 in table 'pc_assets'.
```

---

### `asset delete`

資産レコードをソフトデリート（論理削除）します。

```
uv run asset-manager asset delete \
  --table TABLE_NAME \
  --asset-id INT \
  [--operator TEXT]
```

| オプション | 必須 | 説明 |
|---|---|---|
| `--table` | ✓ | 対象の資産テーブル名 |
| `--asset-id` | ✓ | 削除対象レコードの ID（整数） |
| `--operator` | — | 操作者の auth_id（監査ログ用。省略時は `system`） |

**出力例:**
```
Deleted asset id=1 from table 'pc_assets'.
```

---

### `asset list`

資産テーブルのレコードを一覧表示します。

```
uv run asset-manager asset list --table TABLE_NAME [--include-deleted]
```

| オプション | 必須 | 説明 |
|---|---|---|
| `--table` | ✓ | 一覧表示する資産テーブル名 |
| `--include-deleted` | — | ソフトデリート済みレコードも含めて表示する（フラグ） |

**出力例:**
```
------------------------------------------------------------
  id                  : 1
  asset_name          : ThinkPad X1 Carbon
  auth_id             : tanaka.taro
  storage_location    : 3F-棚A
  created_at          : 2026-03-28 09:00:00+00:00
  updated_at          : 2026-03-28 09:00:00+00:00
  deleted_at          : None
```

---

### `asset history`

資産レコードの変更履歴を新しい順に表示します。

```
uv run asset-manager asset history --table TABLE_NAME --asset-id INT
```

| オプション | 必須 | 説明 |
|---|---|---|
| `--table` | ✓ | 対象の資産テーブル名 |
| `--asset-id` | ✓ | 履歴を確認するレコードの ID（整数） |

**出力例:**
```
[2026-03-28 10:30:00+00:00] storage_location: '3F-棚A' -> '2F-棚B'  (by yamada.hanako)
[2026-03-28 09:00:00+00:00] asset_name: None -> 'ThinkPad X1 Carbon'  (by system)
```

---

## backup（バックアップ管理）

データベースのバックアップ作成と復元を行います。

### サブコマンド一覧

| コマンド | 説明 |
|---|---|
| `backup create OUTPUT_PATH` | 現在のデータベースをバックアップファイルとして出力 |
| `backup restore BACKUP_FILE` | バックアップファイルからデータベースを復元 |

---

### `backup create OUTPUT_PATH`

現在のデータベースを指定されたパスにバックアップとして保存します。

```
uv run main.py backup create backups/backup_20260328.db
```

| 引数 | 説明 |
|---|---|
| `OUTPUT_PATH` | バックアップファイルの出力先パス |

**動作:**

- SQLite 公式 Backup API (`sqlite3.Connection.backup()`) を使用
- WAL モード対応・トランザクション整合保証
- 出力ディレクトリが存在しない場合は自動作成
- 既存ファイルが存在する場合は上書き確認プロンプト

**成功時出力:**
```
Backup completed successfully.
Output: backups/backup_20260328.db
```

---

### `backup restore BACKUP_FILE`

バックアップファイルから現在のデータベースを上書き復元します。

```
uv run main.py backup restore backups/backup_20260328.db
```

| 引数 | 説明 |
|---|---|
| `BACKUP_FILE` | 復元元のバックアップファイルパス |

**動作:**

- 復元前に WARNING プロンプトで確認（デフォルト: N）
- 自動ロールバック保護（復元失敗時は元 DB を自動復旧）
- 復元後にデータベース接続を自動再初期化
- バックアップファイルの SQLite 形式を事前検証

**成功時出力:**
```
Restore completed successfully.
Database restarted.
```

---

## 使用例（資産管理）

### シナリオ: PC 資産の管理フロー

```bash
# 1. PC 管理用の資産テーブルを作成する
uv run asset-manager asset create-table \
  --name pc_assets \
  --description 'PC・ノートパソコン管理台帳' \
  --operator yamada.hanako
# => Created asset table 'pc_assets' (schema_version=1).

# 2. メンバーに PC を割り当てる
uv run asset-manager asset add \
  --table pc_assets \
  --asset-name 'ThinkPad X1 Carbon' \
  --auth-id tanaka.taro \
  --storage-location '3F-棚A' \
  --operator yamada.hanako
# => Added asset id=1 to table 'pc_assets'.

# 3. 資産一覧を確認する
uv run asset-manager asset list --table pc_assets
# => （レコードが1件表示される）

# 4. 保管場所を変更する
uv run asset-manager asset update \
  --table pc_assets \
  --asset-id 1 \
  --storage-location '2F-棚B' \
  --operator yamada.hanako
# => Updated asset id=1 in table 'pc_assets'.

# 5. 資産を廃棄（ソフトデリート）する
uv run asset-manager asset delete \
  --table pc_assets \
  --asset-id 1 \
  --operator yamada.hanako
# => Deleted asset id=1 from table 'pc_assets'.

# 6. 削除済みを含めて一覧を確認する
uv run asset-manager asset list --table pc_assets --include-deleted

# 7. 変更履歴を確認する
uv run asset-manager asset history --table pc_assets --asset-id 1
```

---

## 業務ルール（資産管理）

### メンバー削除制約

アクティブな資産（`deleted_at` が NULL）が 1 件以上紐付いているメンバーはソフトデリートできません。  
事前にすべての資産をソフトデリートするか、別のメンバーへ割り当てを変更してください。

```
Error: Member 'tanaka.taro' cannot be deleted: has active assets in table 'pc_assets'.
```

### auth_id の参照制約

`asset add` の `--auth-id` には、**アクティブなメンバー**（`deleted_at` が NULL）の auth_id のみ指定できます。  
存在しない・または削除済みの auth_id を指定するとエラーになります。

```
Error: Active member with auth_id='tanaka.taro' not found.
```

### テーブル名バリデーション

テーブル名は正規表現 `^[a-z][a-z0-9_]{0,54}$` で検証されます。  
条件を満たさない場合は `ValidationError` となりコマンドは実行されません。

### 予約テーブル名

以下のテーブル名はシステムが使用しており、資産テーブルとして作成できません。

`groups` / `positions` / `members` / `member_history` / `asset_table_metadata` / `asset_history`

### ソフトデリートのみ

`asset delete` は常に論理削除（`deleted_at` タイムスタンプの設定）です。物理削除はできません。  
削除済みレコードを表示するには `asset list --include-deleted` を使用してください。

---

## メタテーブル

### asset_table_metadata

登録済みの資産テーブルをすべて管理するシステムテーブルです。

| カラム | 型 | 説明 |
|---|---|---|
| `id` | INTEGER (PK) | 自動採番の主キー |
| `table_name` | VARCHAR (UNIQUE) | 資産テーブルの名前 |
| `description` | VARCHAR (NULL 可) | テーブルの説明文 |
| `schema_version` | INTEGER | スキーマバージョン（現在は常に 1） |
| `created_at` | DATETIME | テーブル作成日時（UTC） |

`asset create-table` 実行時に自動登録されます。直接編集は行わないでください。

### asset_history

すべての資産テーブルに対するフィールドレベルの変更を一元管理するシステムテーブルです。

| カラム | 型 | 説明 |
|---|---|---|
| `id` | INTEGER (PK) | 自動採番の主キー |
| `table_name` | VARCHAR | 操作対象の資産テーブル名 |
| `asset_id` | INTEGER | 操作対象レコードの ID |
| `field_name` | VARCHAR | 変更されたフィールド名 |
| `old_value` | VARCHAR (NULL 可) | 変更前の値（新規追加時は NULL） |
| `new_value` | VARCHAR (NULL 可) | 変更後の値（削除時は NULL） |
| `operated_at` | DATETIME | 操作日時（UTC） |
| `operator` | VARCHAR | 操作者の auth_id |

`asset add`・`asset update`・`asset delete` の実行時に自動記録されます。  
`asset history` コマンドでこのテーブルの内容を参照できます。

---

*最終更新: 2026-03-28*

---

## CSV インポート機能

### 概要

`group import`、`position import`、`member import`、`asset import` コマンドを使用すると、CSV ファイルから複数レコードを一括で取り込むことができます。

| コマンド | 対象エンティティ |
|---|---|
| `group import --csv PATH` | グループ（部署） |
| `position import --csv PATH` | 役職 |
| `member import --csv PATH` | メンバー |
| `asset import TABLE_NAME --csv PATH` | 資産（指定テーブル） |

**トランザクション:** 1 ファイル全体が単一トランザクションで処理されます。1 行でも失敗した場合、そのファイルのすべての挿入がロールバックされます（全件成功か全件キャンセルの二択）。

**文字コード:** CSV ファイルは UTF-8 エンコーディングで保存してください。

---

### CSV フォーマット仕様

#### グループ CSV

| カラム名 | 必須 | 説明 |
|---|---|---|
| `name` | ✓ | グループ名（重複不可） |

**例:**
```csv
name
Engineering
HR
Marketing
```

---

#### 役職 CSV

| カラム名 | 必須 | 説明 |
|---|---|---|
| `name` | ✓ | 役職名（重複不可） |
| `is_admin` | ✓ | 管理職フラグ（`true` / `false`） |

**例:**
```csv
name,is_admin
Staff,false
Manager,true
Director,true
```

---

#### メンバー CSV

| カラム名 | 必須 | 説明 |
|---|---|---|
| `auth_id` | ✓ | 統合認証 ID（システム全体で一意） |
| `last_name` | ✓ | 姓 |
| `first_name` | ✓ | 名 |
| `email` | ✓ | メールアドレス（アクティブメンバー間で一意） |
| `group_id` | ✓ | 所属グループの ID（整数） |
| `position_id` | ✓ | 役職の ID（整数） |
| `supervisor` | — | 上長の auth_id（非管理職の場合は必須、空欄で None） |
| `operator` | — | 操作者の auth_id（監査ログ用。省略時は `system`） |

> `supervisor` が空欄の場合は上長なし（管理職向け）として扱われます。

**例:**
```csv
auth_id,last_name,first_name,email,group_id,position_id,supervisor,operator
tanaka.taro,田中,太郎,tanaka@example.com,1,2,yamada.hanako,admin
yamada.hanako,山田,花子,yamada@example.com,1,1,,admin
```

---

#### 資産 CSV

対象テーブルは `asset import` コマンドの引数で指定します。テーブルは事前に `asset create-table` で作成しておく必要があります。

| カラム名 | 必須 | 説明 |
|---|---|---|
| `asset_name` | ✓ | 資産の名称・ラベル |
| `auth_id` | ✓ | 割り当て先メンバーの auth_id（アクティブなメンバーのみ可） |
| `storage_location` | — | 保管場所（省略可） |
| `identification_number` | — | 管理番号・シリアル番号など（省略可） |

**例:**
```csv
asset_name,auth_id
ThinkPad-X1,tanaka.taro
iPhone15,yamada.hanako
```

---

### コマンドリファレンス — import

#### `group import`

```
uv run asset-manager group import --csv PATH [--operator OPERATOR]
```

| オプション | 必須 | 説明 |
|---|---|---|
| `--csv` | ✓ | インポートする CSV ファイルのパス |
| `--operator` | — | 操作者の auth_id（監査ログ用。省略時は `system`） |

---

#### `position import`

```
uv run asset-manager position import --csv PATH [--operator OPERATOR]
```

| オプション | 必須 | 説明 |
|---|---|---|
| `--csv` | ✓ | インポートする CSV ファイルのパス |
| `--operator` | — | 操作者の auth_id（監査ログ用。省略時は `system`） |

---

#### `member import`

```
uv run asset-manager member import --csv PATH [--operator OPERATOR]
```

| オプション | 必須 | 説明 |
|---|---|---|
| `--csv` | ✓ | インポートする CSV ファイルのパス |
| `--operator` | — | 操作者の auth_id（監査ログ用。省略時は `system`） |

---

#### `asset import`

```
uv run asset-manager asset import TABLE_NAME --csv PATH [--operator OPERATOR]
```

| 引数・オプション | 必須 | 説明 |
|---|---|---|
| `TABLE_NAME` | ✓ | 取り込み先の資産テーブル名（事前に `asset create-table` で作成が必要） |
| `--csv` | ✓ | インポートする CSV ファイルのパス |
| `--operator` | — | 操作者の auth_id（監査ログ用。省略時は `system`） |

---

### エラー出力

#### 必須カラムの欠落

CSV ファイルに必須カラムが含まれていない場合、インポートを開始せずにバリデーションエラーを表示します。

```
CSV validation error:
Missing required columns:
- email
- group_id
```

#### 行レベルのエラー

特定の行の処理に失敗した場合、対象行番号とエラー理由を表示してロールバックします。

```
Import failed at row 5:
Reason: Duplicate email address
```

#### 存在しない資産テーブル

`asset import` で指定したテーブルが未作成の場合はエラーになります。  
事前に `asset create-table` でテーブルを作成してください。

```
Asset table 'pc_assets' does not exist.
```

#### 成功時の出力

```
Import completed.
Total rows: 120
Inserted: 120
Failed: 0
```

---

### 使用例（CSV インポート）

```bash
# グループを一括取り込みする
uv run asset-manager group import --csv data/groups.csv

# 役職を一括取り込みする
uv run asset-manager position import --csv data/positions.csv

# メンバーを一括取り込みする（操作者指定）
uv run asset-manager member import --csv data/members.csv --operator admin

# PC資産を一括取り込みする（事前に pc_assets テーブルの作成が必要）
uv run asset-manager asset import pc_assets --csv data/pc_assets.csv --operator admin
```

---

### 業務ルール（CSV インポート）

| ルール | 内容 |
|---|---|
| トランザクション | 1 ファイル = 1 トランザクション。1 行でも失敗した場合は全ロールバック |
| 文字コード | UTF-8 エンコーディングのみサポート |
| ヘッダー行 | 1 行目はヘッダー行として処理される。必須カラムが揃っていない場合はインポート不可 |
| 空欄フィールド | `member` の `supervisor`・`operator` カラムは空欄で `None` として扱われる |
| 既存レコードとの重複 | 通常の登録と同じ重複チェックが適用される（auth_id・氏名・メールアドレスの一意性） |
| 上長制約 | メンバー CSV でも通常登録と同じ上長制約が適用される（非管理職は `supervisor` 必須） |

---

*最終更新: 2026-03-28*

---

## Web GUI

Asset Manager には、ブラウザから操作できる Web GUI が搭載されています。  
CLI と同じサービス層・データベースを共有しており、グループ・役職・メンバー・資産の CRUD 操作をブラウザ上で行えます。

---

### 前提条件

| 要件 | 内容 |
|---|---|
| Python | 3.12 以上 |
| パッケージマネージャー | [uv](https://github.com/astral-sh/uv) |
| ブラウザ | 最新の Chrome / Firefox / Edge（Bootstrap 5 はベンダー同梱済みのためオフライン動作可） |

---

### 環境変数の設定

`deploy/env.example` を参考に環境変数を設定します。  
本番環境では `deploy/.env` ファイルを作成して管理することを推奨します。

```bash
cp deploy/env.example deploy/.env
# deploy/.env を編集する
```

| 変数名 | 必須 | デフォルト値 | 説明 |
|---|---|---|---|
| `SECRET_KEY` | ✓ | なし | セッション署名に使用する強力なランダム文字列 |
| `DB_PATH` | — | `data/app.db` | SQLite データベースファイルのパス |
| `AUTH_PROVIDER` | — | `dummy` | 認証プロバイダー（`dummy` / `ldap` / `sso`） |

`SECRET_KEY` はデフォルト値がないため、必ず設定してください。生成例:

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

---

### インストール

```bash
cd /home/yoshi/work/asset-manager
uv sync
```

---

### 開発サーバーの起動

```bash
cd /home/yoshi/work/asset-manager
export SECRET_KEY=$(python -c "import secrets; print(secrets.token_hex(32))")
export AUTH_PROVIDER=dummy
export DB_PATH=data/app.db
uvicorn web_app:app --host 0.0.0.0 --port 8000 --workers 1
```

ブラウザで http://localhost:8000 を開きます。

> **注意:** SQLite の WAL モード制約により、`--workers 1` を必ず指定してください。複数ワーカーでの起動はサポートされていません。

---

### ログイン

`/login` ページで Auth ID を入力してログインします。

| `AUTH_PROVIDER` の値 | 動作 |
|---|---|
| `dummy`（開発用） | 空でない任意の Auth ID を受け付ける（パスワード不要） |
| `ldap` | LDAP 認証（将来実装予定） |
| `sso` | SSO 認証（将来実装予定） |

---

### 機能一覧

| タブ | 機能 |
|---|---|
| **Members** | メンバーの一覧・追加・編集・削除。グループ・役職のドロップダウン選択、上長のオートコンプリート対応 |
| **Groups** | グループの一覧・追加・編集・削除 |
| **Positions** | 役職の一覧・追加・編集・削除（管理職フラグ対応） |
| **資産タブ（動的）** | 登録されている資産テーブルごとにタブが自動生成される。各タブで資産の追加・編集・削除が可能 |

---

### 本番環境へのデプロイ

#### systemd サービス

```bash
# サービスファイルをコピーしてカスタマイズする
sudo cp deploy/asset-manager-web.service /etc/systemd/system/

# /opt/asset-manager/deploy/.env を作成し、本番用の SECRET_KEY を設定する

sudo systemctl daemon-reload
sudo systemctl enable asset-manager-web
sudo systemctl start asset-manager-web
```

サービスの状態確認:

```bash
sudo systemctl status asset-manager-web
```

#### Nginx リバースプロキシ

```bash
sudo cp deploy/nginx.conf /etc/nginx/sites-available/asset-manager
sudo ln -s /etc/nginx/sites-available/asset-manager /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
```

---

### Web テストの実行

```bash
pytest tests/web/ -v
```

---

### アーキテクチャ概要

```
Browser
   ↓
Web GUI (Jinja2 templates + JS)
   ↓
REST API (FastAPI routes in src/api/)
   ↓
Service Layer (src/services/)
   ↓
ORM (SQLAlchemy)
   ↓
SQLite (data/app.db)
```

| コンポーネント | 役割 |
|---|---|
| `web_app.py` | FastAPI エントリーポイント |
| `src/api/routes/` | REST エンドポイント（メンバー・グループ・役職・資産・認証） |
| `src/api/schemas/` | Pydantic リクエスト / レスポンスモデル |
| `src/api/dependencies.py` | DB セッション・認証・CSRF 依存関係 |
| `src/auth/` | AuthProvider 抽象化（dummy / ldap / sso） |
| `src/permissions/` | PermissionService（将来のロールベースアクセス制御向けスタブ） |
| `src/web/templates/` | Jinja2 HTML テンプレート |
| `src/web/static/` | CSS・JavaScript（Bootstrap 5 ベンダー同梱） |
| `deploy/` | systemd ユニットファイルおよび Nginx 設定 |

---

*最終更新: 2026-03-29*
