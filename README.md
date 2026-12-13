\# Migration Check



PythonとMySQLを使用したデータ移行チェックツールです。



\## 概要



移行元データと移行先テーブルのカラム定義を比較し、

データ移行時の問題を検出します。



\## 主な機能



\- MySQLから移行元データを取得

\- INFORMATION\_SCHEMAから移行先の文字数制限を取得

\- 複数カラムの文字数超過チェック

\- 正常データの移行先登録

\- 登録済みデータの重複登録防止

\- エラー内容のCSV出力

\- JSON設定ファイルによるチェック対象の変更

\- MySQLエラーやCSV出力エラーへの対応



\## 使用技術



\- Python 3.11

\- MySQL 8.0

\- mysql-connector-python

\- CSV

\- JSON



\## 実行方法



必要なライブラリをインストールします。



```bash

pip install -r requirements.txt

