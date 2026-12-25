# notehistory

## 查看筆記的修改紀錄

    python3 history.py history notes/範例.md

列出改過這篇筆記的 commit，最新的在最上面。

## 送出同步通知

    python3 history.py sync notes/範例.md

同一次同步裡，每篇筆記只會通知一次，因為重複通知會在筆記庫產生重複的草稿。
