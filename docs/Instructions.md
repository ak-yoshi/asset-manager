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
7. [使用例](#使用例)
8. [業務ルール](#業務ルール)
9. [データベース情報](#データベース情報)
10. [今後の拡張予定](#今後の拡張予定)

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

---

*最終更新: 2026-03-27*
