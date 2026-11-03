# Alpha Universal C6

ESP32-C6 SuperMini 4MB 空調／除濕機控制器，提供 ESPHome 原生 API、網頁控制，以及透過 BLE 配對加入 Thread 的 Matter 功能。

目前發布版本：**v0.6.24**，發布日期：**2026-11-03**。

## 下載與燒錄

- [完整原始碼＋BIN ZIP](releases/v0.6.24/Alpha-Universal-C6-v0.6.24-Matter.zip?raw=true)
- [直接燒錄的 Factory BIN](releases/v0.6.24/alefa-universal.factory.bin?raw=true)
- [下載檔 SHA256](releases/v0.6.24/DOWNLOAD-SHA256.txt)
- [版本說明](docs/CHANGELOG-v0.6.24.txt)與[軟體驗證報告](docs/SOFTWARE-AUDIT-v0.6.24.txt)

從舊版升級請使用 **Factory BIN，位址 0x0**，一併更新分割表，不能只寫 app.bin。**不要勾選 Erase Device／Erase All／整片擦除 Flash**，以保留現有配對資料。

按住 BOOT 再插入 USB，進入下載模式後放開 BOOT；燒錄完成後正常重新啟動。此 4MB 版本採單一應用程式分割區，**更新使用 USB**，未提供 OTA 更新服務。

## 接腳與設定

| 項目 | v0.6.24 設定 |
| --- | --- |
| UART TX | **GPIO20**，連家電 RX |
| UART RX | **GPIO19**，連家電 TX |
| 設定 AP 密碼 | **12345678** |
| 設定／控制頁 | `http://192.168.4.1/`（AP），網頁免登入 |
| 區網網址 | `http://alefa-climate-xxxxxx.local/`，或模組 Wi-Fi IP |
| ESPHome 原生 API | 6053，不需 API 加密金鑰；Wi-Fi 連線時可由 HA 自動發現 |
| Matter | BLE 配對加入 Thread；每台設備獨立產生配對碼與 QR Code |

**GPIO20／19 已與舊版互換。** 目前接線請以[接線說明](wiring/README.md)為準；歷史圖片不適用新版 UART 接腳。不同家電接口的腳序、供電、訊號電壓不同，需使用相符接線及電平轉換，軟體辨識不會改變這些電氣條件。

尚未完成家電通訊握手時，仍可連設定 AP。Matter 配對期間與 Thread 配對完成後，**Wi-Fi／AP、網頁與 ESPHome API 會停用**；這是此版既定運作方式。需要重新設定時，長按 BOOT **10 秒後放開**，清除家電識別、Wi-Fi 與 Matter 配對關係，再重新設定；本片板子的固定配對碼保留。

## v0.6.24 固定配對碼

每片板子各自產生並固定保存 Matter 配對資料；共用 BIN 沒有內建每片板子的碼。重開機、保留資料的正常更新，以及長按 BOOT 10 秒後放開的恢復原廠，都沿用原碼。舊板升級會先搬移有效的舊碼，且在第一次家電握手前就完成保存。

獨立 `alefa_factory` 資料區位於 `0x380000`，原 NVS 的位置與大小不變。資料損壞、儲存失敗或跨板複製時停止配對，不悄悄換碼。共用 Factory BIN 的寫入範圍不涵蓋配對資料區。

**整片擦除 Flash 仍會清掉固定碼。** 如需整片擦除後保留，先依[備份說明](docs/PAIRING-BACKUP.txt)備份，再還原到同一片板子。不要將個別板子的備份上傳 GitHub。若量產要求同批 PIN 絕不重複，需在產線登錄並檢查；獨立隨機生成不等於全球數值絕不重複。

## 裝置與功能

| 協議 | 支援範圍與限制 |
| --- | --- |
| TaiSEIA 空調／除濕機 | 依 tsunglung/taixia 的服務定義實作；依設備回報開放選用功能。 |
| 大金 S21 | 電源、模式、目標溫度、風速；不含 S21 擺風或進階服務。 |
| 三菱電機 CN105 | 標準 2400 8E1 profile；基本控制及回報的擺風。仍為試用支援，非三菱重工／Lossnay。 |
| 大金 X50A | 9600 8E1，基本控制及垂直擺風資料；仍為試用支援，擺風欄位的上游解讀有差異，尚待實機核對。 |

控制器自動探測協議與設備類型，完成匹配握手後才開放控制。它實作上游協議的指定子集，並非包含上游驅動所有功能，也不保證所有品牌／機型皆可使用。[上游來源、固定修訂與授權](universal_c6_components/appliance_auto/SOURCES.txt)列有詳細範圍。

- 空調：冷氣、暖氣、送風、自動、除濕；目標溫度 16–30°C。風速及擺風依協議與機型能力提供。
- 除濕機：Matter 使用 Fan 類型，顯示除濕機，提供電源與風速；進階模式、濕度、計時、滿水狀態等由 ESPHome／網頁提供，依設備回報為準。
- 網頁依識別結果顯示空調或除濕機控制，包含本機 IP；支援時顯示累計能耗 kWh、除濕機滿水狀態。不顯示即時功耗，不含 SHT40。
- RGB：綠色表示有效且最新的家電通訊狀態；紅色表示未完成 Matter 配對時的 Wi-Fi／AP；藍色表示已加入 Matter。重疊狀態以顏色漸變呼吸呈現。
- OpenThread 使用 FTD，具備成為 Router／mesh 中繼的條件；實際角色由 Thread 網路決定。

## 蜂鳴器

具備可寫蜂鳴器功能的 TaiSEIA 設備，在**家電匹配握手完成後滿 3 秒**自動送出一次開啟命令；不是 Wi-Fi／Matter 配對事件。一般狀態輪詢不重複發送。UART 忙碌或能力尚待確認時，會延後至可安全發送時執行；重新握手會開始新的一次排程。

TaiSEIA 空調服務 30、除濕機服務 24：開啟 raw=0，關閉 raw=1。自動動作完成後，使用者可由 HA ESPHome 實體或控制頁手動開關。開啟提示音功能是否立即發聲，仍由家電決定。既有 HA 服務實體按設備類型提供，不支援或尚未確認的服務可能維持未知，控制器會拒絕未確認的寫入。

S21、X50A、CN105 目前未找到可可靠實作的獨立蜂鳴器開關命令，因此不發送該命令，也不新增其蜂鳴器實體。[完整查核紀錄](docs/beeper-protocol-research-2026-11-03.txt)說明來源與限制。CN105 夜間模式不能當作獨立蜂鳴器開關。

## 開發與驗證

此倉庫根目錄的 YAML、分割表與 `universal_c6_components/` 對應 ZIP 中實際編譯來源。使用 **ESPHome 2026.10.1／ESP-IDF 5.5.6**：

```sh
python pairing-qa/build_portal_ui.py --portal universal_c6_components/pairing_portal
esphome compile Universal-C6-Pairing.yaml
node pairing-qa/portal_ui_interactions_0623_check.js
python pairing-qa/fan_portal_regression_0623_check.py
python pairing-qa/identity_0624_check.py
```

主機 C++ 測試需 C++17 g++；網頁測試需 Node.js。發布包通過 10 組軟體檢查與 100 項網頁操作檢查，並核對 Factory／App 結構、SHA256、4MB 分割區、Thread FTD／BLE 設定及編譯來源一致性。完整編譯與測試紀錄包含在 ZIP；其中 SDK 證據檔的 Thread 網路設定欄位已遮蔽。

上述軟體檢查不等同實機驗證；CN105／X50A 的實際機型相容性與 X50A 擺風仍待測試。本次上傳未刷寫模組。

本次上傳的原始碼與 BIN 對應已驗證的 v0.6.24 交付包。ZIP 沒有實機的配對資料、私人 Wi-Fi 憑證或可用的 Thread 網路資料；預設 AP 密碼 `12345678` 是使用者指定的公開設定入口密碼，與 Matter 配對碼分開。[公開內容核對紀錄](releases/v0.6.24/PUBLICATION-AUDIT.json)記錄完整包檢查範圍與雜湊。

舊版說明保留於 [docs/history/](docs/history/)，Git 提交歷史與既有檔案保留。原始碼更新不會刷寫任何模組。
