# AFW01｜格力與美的空調 UART 通訊筆記

範圍是室內機主板與原廠 Wi-Fi 模組間的 UART。資料來自開源實作及作者量測，未在 AFW01 上實機驗證，也未涵蓋室外機總線、線控器或所有同品牌機種。下文十六進位封包以空格分隔，LEN 代表長度欄位。

| 項目 | 格力 Gree | 美的 Midea |
| --- | --- | --- |
| 優先比對對象 | GRJWB04-J／CS532AE | ESPHome Midea 支援的一般機型 |
| UART | 4800，8E1（偶同位） | 9600，8N1（無同位） |
| 特徵 | 7E 7E LEN CMD | AA LEN AC SYNC |
| 查詢 | CMD 01 加上不更新旗標 | 資料區 41 81 |
| 寫入 | CMD 01 搭配更新旗標 | 資料區 40 |
| 其他版本 | CS532AX 的發送長度有差異 | PortaSplit 的同步位元組有差異 |

## 格力

[maxrd 說明與模組照片](https://github.com/maxrd/esphome_gree_ac)列出 GRJWB04-J 與 CS532AE。其[範例設定](https://github.com/maxrd/esphome_gree_ac/blob/91f280231ff3fdc2eeb0f59857254aee8e24ad82/examples/Gekkehenkie11.yaml#L41-L76)仍引用 gekkehenkie11 分支，重現時須核對實際載入來源。元件名稱為 sinclair_ac。

- [封包常數](https://github.com/maxrd/esphome_gree_ac/blob/91f280231ff3fdc2eeb0f59857254aee8e24ad82/components/sinclair_ac/esppac_cnt.h)與[收發程式](https://github.com/maxrd/esphome_gree_ac/blob/91f280231ff3fdc2eeb0f59857254aee8e24ad82/components/sinclair_ac/esppac_cnt.cpp#L517-L646)顯示，送出 7E 7E 2F 01，後接 45 個資料位元組和 1 個校驗位元組，共 50 位元組。從 LEN 加到資料末端取低 8 位。室內機狀態回覆 CMD 為 31，與 LEN 分開判斷。
- [查詢與設定](https://github.com/maxrd/esphome_gree_ac/blob/91f280231ff3fdc2eeb0f59857254aee8e24ad82/components/sinclair_ac/esppac_cnt.cpp#L177-L205)共用命令。資料區從 0 起算，查詢設 data[11] 的 0x08 位元，保留必要常數，不送 data[3] = 0xAF 的更新動作。寫入起始與後續清除應分開處理。
- [CS532AX 實測紀錄](https://github.com/bekmansurov/gree-hvac-protocol#packet-structure)的送出 LEN 為 2C，回報 LEN 有 2F 或 31。不能把 maxrd 發送長度套用到全部機型。
- 回風溫度解碼也須比對。[maxrd](https://github.com/maxrd/esphome_gree_ac/blob/91f280231ff3fdc2eeb0f59857254aee8e24ad82/components/sinclair_ac/esppac_cnt.cpp#L741-L749)使用 raw − 40，[piotrva](https://github.com/piotrva/esphome_gree_ac/blob/main/components/sinclair_ac/esppac_cnt.cpp#L635-L644)使用 (raw − 16) / 2。應取得同機型的原廠讀值及原始封包驗證。
- maxrd 的靜音只作用於模組送出的指令。遙控器操作仍可發聲。

## 美的

[ESPHome Midea 文件](https://esphome.io/components/climate/midea/)說明硬體與功能，[dudanov/MideaUART](https://github.com/dudanov/MideaUART)提供 C++ 實作。

- [框架與校驗](https://github.com/dudanov/MideaUART/blob/eeea6c3e9b4474f067054592b435be1c4e466815/src/Frame/Frame.cpp)使用 AA 起始，AC 表示空調類型。一般 SYNC = LEN XOR 0xAC。外層從 LEN 加到末端含校驗位元組，低 8 位應為 0。控制和狀態資料還要驗證內層 CRC-8。
- [空調資料定義](https://github.com/dudanov/MideaUART/blob/eeea6c3e9b4474f067054592b435be1c4e466815/include/Appliance/AirConditioner/StatusData.h#L69-L168)列有 B5 能力查詢、41 81 狀態查詢、40 控制。能力查詢無回覆時，仍可檢查一般狀態回覆。這些值是資料區開頭，單獨送出無效。
- [PortaSplit](https://esphome.io/components/climate/midea_portasplit/)的空調指令須用 SYNC = 00，另作相容性測試。
- [msmart 能耗解析](https://github.com/mill1000/midea-msmart/blob/main/msmart/device/AC/command.py#L1265-L1331)可供比對 C1 第 4 組的累計能耗。實機需確認有回覆、編碼及單位正確，才顯示 kWh。即時瓦數不能當成累計用電。

## AFW01 接線與驗證建議

- 沿用 GPIO20 TX → 空調 RX、GPIO19 RX ← 空調 TX，這兩種 UART 不用 AUX。上述兩家參考機型皆採 5 V 邏輯，須在線束端完成與 C6 的 3.3 V 電平匹配。AFW01 電源降壓不會一併轉換 UART。接線前按機型確認電源、隔離、接頭方向與腳序，勿直接套用其他品牌線序。
- 先用原廠模組建立比對樣本。確認電氣介面後優先被動接收，再測試已核對的狀態查詢。建議連續兩個回覆的長度、命令、校驗和欄位均正確後才鎖定協議。未識別前禁止送開關、溫度或蜂鳴器寫入命令。
- 實機依序驗證開關、五種模式、16–30 °C、風速、上下與左右擺風、遙控器回報、斷線重連。機型不支援的功能留空。兩家都須區分單次命令音與獨立可讀寫的蜂鳴器開關，只有後者才適用握手 3 秒後開啟一次的規則。
