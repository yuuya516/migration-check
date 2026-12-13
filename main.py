
import csv
import json
import re
from getpass import getpass

import mysql.connector


CONFIG_FILE = "migration_config.json"


# 設定ファイルを読み込む
def load_config():
    with open(CONFIG_FILE, "r", encoding="utf-8") as file:
        config = json.load(file)

    required_keys = [
        "database",
        "source_table",
        "destination_table",
        "key_column",
        "check_columns"
    ]

    for key in required_keys:
        if key not in config:
            raise ValueError(f"設定項目 {key} がありません。")

    # SQLに使用する名前が安全な形式か確認
    names = [
        config["database"],
        config["source_table"],
        config["destination_table"],
        config["key_column"]
    ] + config["check_columns"]

    for name in names:
        if not isinstance(name, str) or not re.fullmatch(
            r"[A-Za-z_][A-Za-z0-9_]*", name
        ):
            raise ValueError(f"不正なテーブル名・カラム名です: {name}")

    if not isinstance(config["check_columns"], list):
        raise ValueError("check_columnsはリストで指定してください。")

    if not config["check_columns"]:
        raise ValueError("チェック対象カラムがありません。")

    if config["key_column"] in config["check_columns"]:
        raise ValueError("key_columnをcheck_columnsに含めないでください。")

    if len(set(config["check_columns"])) != len(config["check_columns"]):
        raise ValueError("チェック対象カラムが重複しています。")

    config["all_columns"] = [
        config["key_column"]
    ] + config["check_columns"]

    return config


# MySQL接続
def connect_db(config):
    password = getpass("MySQLのパスワードを入力してください: ")

    conn = mysql.connector.connect(
        host="localhost",
        user="root",
        password=password,
        database=config["database"]
    )

    print("MySQLに接続しました。")
    return conn


# 移行元データ取得
def get_source_data(conn, config):
    cursor = conn.cursor(dictionary=True)

    try:
        columns = ", ".join(config["all_columns"])

        sql = f"""
        SELECT {columns}
        FROM {config["source_table"]}
        """

        cursor.execute(sql)
        return cursor.fetchall()

    finally:
        cursor.close()


# 移行先の文字数制限を取得
def get_column_limits(conn, config):
    cursor = conn.cursor(dictionary=True)

    try:
        sql = """
        SELECT COLUMN_NAME, CHARACTER_MAXIMUM_LENGTH
        FROM INFORMATION_SCHEMA.COLUMNS
        WHERE TABLE_SCHEMA = %s
        AND TABLE_NAME = %s
        """

        cursor.execute(
            sql,
            (config["database"], config["destination_table"])
        )

        columns = cursor.fetchall()

        limits = {
            row["COLUMN_NAME"]: row["CHARACTER_MAXIMUM_LENGTH"]
            for row in columns
        }

        for column in config["check_columns"]:
            if column not in limits or limits[column] is None:
                raise ValueError(
                    f"移行先カラム {column} が見つからないか、"
                    "文字数制限がありません。"
                )

        return limits

    finally:
        cursor.close()


# 複数カラムの文字数チェック
def check_data(source_data, column_limits, config):
    migration_success = []
    migration_errors = []

    for user in source_data:
        has_error = False

        for column in config["check_columns"]:
            value = user[column]
            max_length = column_limits[column]

            if value is not None and len(value) > max_length:
                has_error = True

                migration_errors.append({
                    "user_id": user[config["key_column"]],
                    "column_name": column,
                    "value": value,
                    "actual_length": len(value),
                    "max_length": max_length
                })

        if not has_error:
            migration_success.append(user)

    return migration_success, migration_errors


# 正常データを登録
def insert_success_data(conn, migration_success, config):
    cursor = conn.cursor(dictionary=True)

    insert_count = 0
    skip_count = 0

    try:
        key_column = config["key_column"]
        destination_table = config["destination_table"]
        columns = config["all_columns"]

        cursor.execute(
            f"SELECT {key_column} FROM {destination_table}"
        )

        existing_ids = {
            row[key_column] for row in cursor.fetchall()
        }

        column_names = ", ".join(columns)
        placeholders = ", ".join(["%s"] * len(columns))

        sql = f"""
        INSERT INTO {destination_table}
        ({column_names})
        VALUES ({placeholders})
        """

        for user in migration_success:
            user_id = user[key_column]

            if user_id in existing_ids:
                skip_count += 1
                continue

            values = tuple(user[column] for column in columns)

            cursor.execute(sql, values)

            insert_count += 1
            existing_ids.add(user_id)

        conn.commit()

        return insert_count, skip_count

    except mysql.connector.Error:
        conn.rollback()
        raise

    finally:
        cursor.close()


# エラーCSV出力
def export_csv(migration_errors):
    with open(
        "migration_errors.csv",
        "w",
        newline="",
        encoding="utf-8-sig"
    ) as file:

        fieldnames = [
            "user_id",
            "column_name",
            "value",
            "actual_length",
            "max_length"
        ]

        writer = csv.DictWriter(
            file,
            fieldnames=fieldnames
        )

        writer.writeheader()
        writer.writerows(migration_errors)

    print("migration_errors.csv を出力しました。")


# 結果集計
def print_summary(
    total_count,
    success_count,
    error_user_count,
    error_detail_count,
    insert_count,
    skip_count
):
    success_rate = (
        success_count / total_count * 100
        if total_count else 0
    )

    error_rate = (
        error_user_count / total_count * 100
        if total_count else 0
    )

    print("\n===== 移行結果 =====")
    print(f"総件数: {total_count}件")
    print(f"正常件数: {success_count}件")
    print(f"エラー対象件数: {error_user_count}件")
    print(f"エラー項目数: {error_detail_count}件")
    print(f"正常率: {success_rate:.1f}%")
    print(f"エラー率: {error_rate:.1f}%")

    print("\n===== 登録結果 =====")
    print(f"新規登録件数: {insert_count}件")
    print(f"スキップ件数: {skip_count}件")


# メイン処理
def main():
    conn = None

    try:
        config = load_config()

        print("設定ファイルを読み込みました。")
        print(f"チェック対象: {config['check_columns']}")

        conn = connect_db(config)

        source_data = get_source_data(conn, config)
        column_limits = get_column_limits(conn, config)

        print("\n移行先の文字数制限:")
        for column in config["check_columns"]:
            print(f"{column}: {column_limits[column]}文字")

        migration_success, migration_errors = check_data(
            source_data,
            column_limits,
            config
        )

        error_user_ids = {
            error["user_id"] for error in migration_errors
        }

        print("\n===== エラー詳細 =====")
        for error in migration_errors:
            print(
                f"user_id={error['user_id']} "
                f"カラム={error['column_name']} "
                f"文字数={error['actual_length']} "
                f"制限={error['max_length']}"
            )

        insert_count, skip_count = insert_success_data(
            conn,
            migration_success,
            config
        )

        print_summary(
            total_count=len(source_data),
            success_count=len(migration_success),
            error_user_count=len(error_user_ids),
            error_detail_count=len(migration_errors),
            insert_count=insert_count,
            skip_count=skip_count
        )

        try:
            export_csv(migration_errors)
        except OSError as e:
            print(f"CSV出力エラー: {e}")

    except mysql.connector.Error as e:
        print(f"MySQLエラー: {e}")

    except (ValueError, KeyError, TypeError) as e:
        print(f"設定・データエラー: {e}")

    except (OSError, json.JSONDecodeError) as e:
        print(f"設定ファイル読み込みエラー: {e}")

    finally:
        if conn is not None and conn.is_connected():
            conn.close()
            print("\nMySQLとの接続を終了しました。")


if __name__ == "__main__":
    main()
