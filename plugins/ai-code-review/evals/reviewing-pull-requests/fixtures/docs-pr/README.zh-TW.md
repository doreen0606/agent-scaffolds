# linkdigest

把你的收藏整理成 Markdown 筆記。

## 使用方式

### 1. 產生草稿

    linkdigest draft --limit 20

### 2. 確認

    linkdigest confirm

這個指令取代了舊版的 review，用法和以前一樣。

### 3. 發布

    linkdigest publish --vault ~/Notes

為了避免之前發生過的重複發布問題，現在只會發布確認過的草稿。
