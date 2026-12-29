# AFW01 線控版智慧控制器　v0.7.13

**2026-12-29**　ESP32-C6 SuperMini 4 MB · 空調與除濕機 · Matter over Wi-Fi · Home Assistant（ESPHome）· MQTT · 選配米家

控制器會依接入的家電切換控制頁。空調可使用「Apple 家庭風速相容」，除濕機可選擇米家溫度欄的顯示方式。實際可用功能依家電協議及機型而定。

## 下載與製作

| 需要的資料 | 檔案 |
| --- | --- |
| 韌體、原始碼與測試 | [AFW01 v0.7.13 ZIP](releases/v0.7.13/AFW01-v0.7.13.zip?raw=true) · [Factory BIN](releases/v0.7.13/alefa-universal.factory.bin?raw=true) · [App BIN](releases/v0.7.13/alefa-universal.app.bin?raw=true) |
| 載板、外殼與接線圖 | [硬體整包 ZIP](releases/v0.7.13/AFW01-Hardware-P19-H4.zip?raw=true) · [下載檔 SHA-256](releases/v0.7.13/DOWNLOAD-SHA256.txt) |
| PCB 與零件 | [嘉立創 EDA 專業版](hardware/pcb/AFW01-PCB.epro2?raw=true) · [標準版](hardware/pcb/AFW01-PCB.json?raw=true) · [Gerber](hardware/pcb/AFW01-Gerber.zip?raw=true) · [BOM](hardware/pcb/BOM.csv) · [焊接說明](hardware/pcb/README.md) |
| P19-H4 外殼 | [白色上蓋 STL](hardware/enclosure/print/lid_PLP1_188_F_310.stl) · [橙色下殼 STL](hardware/enclosure/print/base_H4.stl) · [試片與裝配說明](hardware/enclosure/README.md) |
| 接線 | [完整指南 PDF，7 頁](releases/v0.7.13/AFW01-Wiring-R5-zh-TW.pdf) · [無載板單頁 PDF](releases/v0.7.13/AFW01-No-PCB-zh-TW.pdf) · [無載板圖片](wiring/AFW01-No-PCB-zh-TW.png) · [腳位對照](wiring/README.md) |

[PCB 正面絲印](hardware/pcb/layout.png)已更新為 **AFW01**，位置在 C6 模組下方。裝置沿用 `alefa-climate-xxxxxx.local` 網址格式。電路、板框、韌體及每板的配對機制均維持不變。**沒有載板時，請看[無載板接線圖](wiring/README.md#無載板接法)。** 請由合格人員依實機確認電源、隔離及電平，線束接至 GPIO 的一端僅可用 3.3 V 邏輯。

[操作與驗收](TESTS.md) · [MQTT 設定](MQTT.md) · [每板配對身分備份](docs/PAIRING-BACKUP.txt) · [分區表](Climate-C6-Pairing-partitions.csv)

## 選擇燒錄檔

**先將家電斷電並拔除整條家電線束，再單獨使用 C6 的 USB-C 資料線燒錄。接回家電前要先拔掉 USB。** 此版使用 USB 更新，沒有 OTA。

| 使用情境 | 選一個檔案 | 寫入位址 |
| --- | --- | --- |
| 已確認分區相同的原機升級，工具可指定位址 | [alefa-universal.app.bin](releases/v0.7.13/alefa-universal.app.bin?raw=true) | `0x10000` |
| 新板或使用只接受完整映像的工具，例如 ESPHome Web | [alefa-universal.factory.bin](releases/v0.7.13/alefa-universal.factory.bin?raw=true) | `0x0` |

- **舊板請勿整片清除 Flash。** 遇到會強制清除的工具，請改用能指定寫入位址並保留其他分區的工具。請勿把 `app.bin` 寫到 `0x0`。完整映像已含開機載入程式和分區表。
- 每板的 Matter 配對身分位於獨立分區 `0x380000`，使用者資料從 `0x390000` 開始。共用映像不含這兩段資料。相同分區的原機更新無須重設 Wi-Fi、重新辨識家電或重設 Matter。
- 若工具無法連線，可先拔掉 USB，按住 BOOT 再插入 USB，接好後放開 BOOT。正常啟動後才使用下方的按鍵操作。

## 第一次連線與日後改網路

1. 未儲存 Wi-Fi 時，開機立即開啟設定熱點 `alefa-climate-xxxxxx`，密碼 `12345678`。連上後若未自動出現設定頁，請開啟 <http://192.168.4.1/>。
2. 先記下控制頁上的 `.local` 網址，選擇家中的 2.4 GHz Wi-Fi，輸入密碼並儲存。手機連回家中網路後，以該網址或路由器分配的 IP 開啟控制頁。
3. 已儲存 Wi-Fi 時，開機後 60 秒仍未連上才會自動開啟熱點。開啟熱點期間，控制器仍會嘗試連接家中 Wi-Fi。首次連上或重新連上家中 Wi-Fi 後會立即關閉熱點，即使手機仍連著熱點。若已連上家中 Wi-Fi，短按 BOOT 5 下可暫時開啟熱點來修改設定。正常連上後才發生的斷線會嘗試重連，需要熱點時請短按 BOOT 5 下。
4. **連續 15 分鐘沒有裝置連上熱點**，熱點會關閉並鎖定 Wi-Fi 與 MQTT 設定。手機只透過家中網路瀏覽不會延長這段時間。若有裝置連上熱點，從最後一台離開後重新計時。熱點關閉後可短按 BOOT 5 下再開，或重新開機讓控制器依連線情況判斷。
5. 熱點關閉不影響家中 Wi-Fi 上的家電控制、ESPHome、MQTT 與 Matter。Home Assistant 可透過 ESPHome 整合自動發現，手動加入時填 `alefa-climate-xxxxxx.local` 或本機 IP，連接埠 `6053`。

若家中路由器也使用 192.168.4.0/24 網段，熱點與區網同時開啟時可能發生位址衝突。請優先在熱點上完成設定。

## BOOT 按鍵

| 正常開機後的操作 | 效果 |
| --- | --- |
| 快速短按 **5 下**，停約 1 秒 | 開啟設定熱點，同時開放從家中區網或熱點修改 Wi-Fi 與 MQTT |
| 快速短按 **10 下** | 清除已記住的家電辨識資料並重新啟動，重新掃描家電。保留 Wi-Fi、MQTT 與 Matter 配對 |
| **長按至少 10 秒再放開** | 只要求選配米家模組重新配對 |

短按每次約 0.05～0.65 秒，連按時兩次放開之間不要超過 1 秒。要重新辨識時連續按完 10 下，第 5 下後不要停頓。**Matter 配對及重設均在家中區網的網頁操作。**

## 板載 RGB

**綠燈只看家電通訊，紅燈只看家中 Wi-Fi。** 開啟熱點或手機接入熱點均不觸發紅燈，家電連線不受熱點影響。開發板獨立的電源指示燈不受此設定影響。

| 燈色 | 條件 |
| --- | --- |
| 紅 | 已連上家中 Wi-Fi |
| 綠 | 已辨識相符家電且仍收到有效回報。失去通訊後會等到逾時才熄滅 |
| 藍 | 已完成至少一個 Matter 配對且家中 Wi-Fi 已連線 |
| 熄滅 | 以上條件都未成立 |

多項同時成立時，顏色輪流漸變呼吸。藍燈只表示已儲存配對和 Wi-Fi 連線狀態。MQTT 的實際連線狀態請看控制頁。

## 家電辨識與換機

同一個 BIN 支援以下協議。**請依實際模組接口選用相符的線束。** 軟體無法辨識電壓、隔離及接線方向。AFW01 降壓只供電，訊號電平匹配與必要隔離需在線束端處理，勿將 5 V 訊號直接接到 C6 GPIO。外形類似 USB 的家電接口也不可接電腦。

| 控制器端 | 引腳及適用協議 |
| --- | --- |
| 家電 UART | TX GPIO20 → 家電 RX，RX GPIO19 ← 家電 TX，AUX 留空。TaiSEIA 空調與除濕機、大金 S21／X50A、三菱電機 CN105、格力 Gree、美的 Midea、富士通 TFSXW1 相容介面 |
| 三菱重工 MHI CNS SPI | MISO GPIO20、MOSI GPIO19、SCK GPIO18，控制器為從機 |
| 米家 12G 選配模組 | 獨立 UART，C6 TX GPIO6、RX GPIO7 |

新板先監聽 MHI，再掃描 UART。初次辨識請預留一到兩分鐘。首次確認後會自動重開一次建立對應實體，收到相符的有效狀態才開放控制。只插 USB 且從未接過家電時可先設定 Wi-Fi 與 MQTT。

已記住的家電會優先驗證，遇到不相符的設備不會自行覆寫。換機後若需要重新辨識，請短按 BOOT 10 下。若空調換成除濕機等情況導致原平台仍顯示舊功能，再從家中網路的網頁重設 Matter 並重新配對。

- 日立、國際牌或大金使用 TaiSEIA 時依設備回報辨識。品牌與插頭外觀無法保證協議相容。同協議且未回報可區分型號的家電可能無法區分。
- 格力短封包除濕固定低風速，美的自動模式固定自動風速。部分機型會限制溫度或擺風方向。參考 [格力與美的 UART 筆記](pairing-qa/Gree-Midea-UART.md)。
- 富士通以 UTY-TFSXW1 相容介面為範圍，握手、讀取、寫入及斷線重連均採 TX／RX 雙向反相。暖氣 16～30 °C，冷氣、除濕和自動 18～30 °C，送風不寫入目標溫度。其他富士通接口需另行確認。來源與授權見 [元件說明](universal_c6_components/appliance_auto/SOURCES.txt)。

## Matter over Wi-Fi

- 先讓控制器完成家電辨識，並連上家中 Wi-Fi。手機、控制器與 Matter 平台需能在區網互通，允許 IPv6 與 mDNS 多播。請用家中區網的 `.local` 網址或 IP 開啟「Matter 配對」。手動開啟熱點期間也能在家中區網操作，透過 `192.168.4.1` 的熱點頁面則無法配對或重設。
- 使用支援區網配對的平台掃描 QR Code，或在同一支手機複製手動配對碼。配對視窗逾時可按「重新開啟配對」。成功後頁面會隱藏配對碼。要加入第二個平台，請優先使用原平台的分享功能。
- **確定要解除所有 Matter 平台時**，建議先從原平台移除舊配件。展開「重設 Matter 配對」，按「解除所有 Matter 配對」，輸入大寫 `RESET` 確認。這會解除所有平台的連結，相關自動化可能需要重設。原有 Wi-Fi、MQTT、家電辨識與每板固定配對碼會保留。
- 從舊版 Thread 升級時，請先確認家中 Wi-Fi、IPv6 與原平台連線。需要重新配對時請使用本版頁面的 QR Code。此版不提供 Thread 中繼或藍牙配網。熱點密碼與 Matter 配對碼分開，請妥善保存每板的配對碼。

## 空調自動風速與 Matter

**v0.7.13 預設開啟「Apple 家庭風速相容」。** 在家電辨識完成後，打開本機控制頁的「空調控制」就可以切換。設定保存在本機，下一次家電狀態更新後生效，毋須重新配對。除濕機不會顯示這個選項。

| 相容設定 | 空調自動調速時的 Matter 顯示 |
| --- | --- |
| 開啟 | 使用上一次運轉時收到的固定檔位，重開機後尚未收到固定檔時使用低速（33%）。避免自動風速讓滑桿收到空值或 0% |
| 關閉 | 保留 Matter 原生 Auto，讓支援自動模式的平台顯示「自動」。手動設定欄位留空，目前風速沿用上一次固定檔位或低速 |

這項設定會影響**所有連到這台控制器的 Matter 平台**與依賴風速狀態的自動化。顯示值不是實測轉速。切換選項不會對家電送出調速、開關或模式指令。實際自動狀態請看本機控制頁或 ESPHome 空調實體。若要恢復自動，請在控制頁點「風速 → 自動」。

**如何從自動改為手動**　把 Matter 滑桿移到其他檔位，等家電回報。若要選用滑桿原本顯示的檔位，先切到另一檔再切回來。平台或 SDK 可能忽略相同的值。也可以從控制頁直接選擇低、中、高。

1～33% 為低速，34～66% 為中速，67～100% 為高速。中速統一回報 66%。**明確設定 0% 仍代表關機。** 美的自動運轉、部分格力除濕等鎖定風速的機型或模式仍依家電限制。已進行電腦端測試，Apple 家庭滑桿顯示仍待手機實測。

## 米家溫度欄顯示濕度

控制器連上除濕機後，開啟控制頁，在「除濕機控制」下方切換「米家溫度欄顯示濕度」。設定儲存在本機，重新送電後沿用。

| 開關 | 米家環境溫度欄 |
|---|---|
| 開啟（預設） | 顯示實測相對濕度的數字。例如濕度 65% 時顯示 65°C。米家面板單位維持 °C |
| 關閉 | 固定傳送 25°C，僅供顯示，請勿用作實測溫度 |

切換後，下一次米家模組輪詢就會使用新值。App 更新速度由模組和網路決定。此設定只改變除濕機傳給米家的顯示資料，實際目標濕度、控制頁、ESPHome 和 MQTT 的實測濕度均保留。接上空調時照常傳送回風溫度。

## 除濕機自動風速

**在 Home Assistant 中請選 ESPHome 的數值實體「除濕風速 DH Fan Level」**，範圍為 0～4。設為 0 啟用自動風速，1～4 為固定風量。若更新後仍只能選 1～4，請先核對版本，再重新載入該裝置的 ESPHome 整合。控制頁的除濕機風速區也可按「自動」。

| 米家 12G 風速碼 | 除濕機風量等級 `0x0E` | ESPHome 數值 |
|---|---|---|
| `00` | 自動 | 0 |
| `01` 或 `02` | 第 1 段 | 1 |
| `03` | 第 2 段 | 2 |
| `04` | 第 3 段 | 3 |
| `05` | 第 4 段 | 4 |

米家面板維持除濕模式。米家只改風速或 ESPHome 寫入風速數值時，電源 `0x00`、擺風 `0x08` 均維持原狀。模擬器 v1.5.3 可在「風量等級」確認自動為 0，另有「自動出風」欄位顯示 `0x08`。

原生風扇實體與 Matter 風扇使用四段固定風速，**0% 仍是關機**。啟用自動時，若電源開啟，這兩個介面保留最後一個固定檔位，重啟後還沒有固定檔位時暫以第 1 段表示開機。請以風速數值實體、米家或控制頁查看自動狀態。檔位不代表實測轉速。

對照 [taixia 服務編號](https://github.com/tsunglung/taixia/blob/master/components/taixia/taixia.h#L103-L118)、[日立除濕機欄位](https://github.com/qqaatw/LibJciHitachi/blob/master/JciHitachi/model.py#L397-L406) 與[風速值](https://github.com/qqaatw/LibJciHitachi/blob/master/JciHitachi/model.py#L600-L623)。各品牌和機型支援的檔位可能不同，請以家電實際回報為準。

## 富士通握手與通訊

以 [ESP32-C3 的富士通元件](https://github.com/martinhladil/esphome_fujitsu_ac/tree/c0b3a533f5428bc1f10fb4cfb9fe1cd249ac9cbb) 為通訊基準，適用 UTY-TFSXW1 相容介面。AFW01 保留多品牌自動辨識及原有的實體。

- 以 9600 8N1 雙向反相直接送 Init1、Init2，讀取 11 個能力暫存器，接著交替讀取 A、B 各 9 個暫存器。辨識時要求兩次 A 組有效資料。
- 正常輪詢間隔 400 ms，等候回覆 200 ms。已連線時連續 5 次未收到有效回覆才重新握手。
- 控制時逐筆寫入變動的暫存器，再整批回讀。以回讀或後續輪詢結果確認家電狀態。支援項目依設備能力與模式而定。

### 用 CH340 測試

先拔除家電整條線束。用 C6 的 USB-C 供電，接 3.3 V 邏輯的 CH340，GPIO20 TX 接 RX、GPIO19 RX 接 TX，兩者共地，不接 CH340 的 VCC。僅供模擬測試，切勿把 CH340 直接接家電。

開啟 [TaiSEIA Lab v1.5.6](https://shihkefa.github.io/taiseia-device-lab/dist/index.html?v=1.5.6)，選「富士通 CH340 讀寫實驗」和 CH340 的連接埠。24000 是網頁端的取樣速率，AFW01 仍使用反相 9600。確認模擬器與 AFW01 雙方均顯示連線後，再從 ESPHome 調整溫度、風速等，核對模擬器與控制頁的實際值。切換已綁定的家電類型時才需要短按 BOOT 10 下重新辨識。

## 使用範圍

本機控制頁使用明文 HTTP 且無登入，ESPHome API 未啟用加密。請只在可信任的網路使用，勿轉發到公網。區網內可存取網頁的人可能操作家電、看到開放中的配對資訊或重設 Matter。MQTT 啟用 TLS 仍需保護設定頁所在的網路。

此為開發測試版，使用範例 Matter 裝置證明憑證。平台可能提示未認證或限制加入。交付範圍不含各品牌實機驗收與產品認證。主程式為 [Universal-C6-Pairing.yaml](Universal-C6-Pairing.yaml)，建置環境為 ESPHome 2026.10.1 與 ESP-IDF 5.5.6。


## 從 Git 原始碼建置

在倉庫根目錄執行下列指令。若修改 `portal.html`，請先重新產生內嵌網頁。測試需要 Python 3.10 以上、支援 C++17 的 g++ 和 Node.js。

```sh
python -B pairing-qa/build_portal_ui.py --portal universal_c6_components/pairing_portal
esphome compile Universal-C6-Pairing.yaml
python -B pairing-qa/run_afw01_0713.py --out validation
```

## 致謝

感謝以下專案的作者、維護者，以及分享接線方式、通訊封包和實測結果的社群成員。這些資料讓 AFW01 能逐項核對不同家電的握手、讀取與控制行為。

### 家電通訊

| 介面 | 參考專案與貢獻者 |
| --- | --- |
| TaiSEIA 空調與除濕機 | [tsunglung／taixia](https://github.com/tsunglung/taixia) 的服務定義與各品牌範例、[qqaatw／LibJciHitachi](https://github.com/qqaatw/LibJciHitachi) 的日立風量資料，以及 [slee124565／twseia](https://github.com/slee124565/twseia) 的測試封包 |
| 大金 S21 | [asund／esphome-daikin-s21](https://github.com/asund/esphome-daikin-s21)、原作者 [joshbenner](https://github.com/joshbenner/esphome-daikin-s21)、協助除錯的 [amzaldua](https://github.com/amzaldua) 與 [RevK／Faikout](https://github.com/revk/xESP32-Faikout) 社群 |
| 大金 X50A | [MaxMacSTN／Daikin2MQTT](https://github.com/maxmacstn/Daikin2MQTT) 和 [RevK／xESP32-Faikout](https://github.com/revk/xESP32-Faikout) 的封包與控制欄位 |
| 三菱電機 CN105 | [xangin 的設定範例](https://github.com/xangin/MitsubishiCN105ESPHome)、[echavet 與 MitsubishiCN105ESPHome 團隊](https://github.com/echavet/MitsubishiCN105ESPHome)，以及 [Geoff Davis](universal_c6_components/appliance_auto/CN105-LICENSE) |
| 三菱重工 CNS | [xangin／mhi-ac-ctrl-esp32-c3](https://github.com/xangin/mhi-ac-ctrl-esp32-c3)、[Harm Berntsen／mhi-ac-ctrl-esp32](https://github.com/hberntsen/mhi-ac-ctrl-esp32) 和 absalom-muc 的 [MHI-AC-Trace](https://github.com/absalom-muc/MHI-AC-Trace) 與 [MHI-AC-Ctrl](https://github.com/absalom-muc/MHI-AC-Ctrl) |
| 富士通 TFSXW1 | [Benas Ragauskas／FujitsuAC](https://github.com/Benas09/FujitsuAC) 的暫存器與通訊實作、[martinhladil／esphome_fujitsu_ac](https://github.com/martinhladil/esphome_fujitsu_ac) 的反相讀寫流程與測試程式 |
| 格力 | [maxrd](https://github.com/maxrd/esphome_gree_ac) 和 [piotrva](https://github.com/piotrva/esphome_gree_ac) 的 ESPHome 元件，以及 bekmansurov 的 [協議筆記](https://github.com/bekmansurov/gree-hvac-protocol) 與 [esphome_gree_hvac](https://github.com/bekmansurov/esphome_gree_hvac) |
| 美的 | [Sergey Dudanov／MideaUART](https://github.com/dudanov/MideaUART)、[mill1000／midea-msmart](https://github.com/mill1000/midea-msmart) 和 [ESPHome](https://github.com/esphome/esphome) 的空調元件與文件 |

### 平台與工具

- **韌體與連線**　感謝 [ESPHome](https://github.com/esphome/esphome)、[Home Assistant](https://github.com/home-assistant/core)、[PlatformIO](https://github.com/platformio/platformio-core) 及 Espressif 的 [ESP-IDF](https://github.com/espressif/esp-idf)、[ESP-Matter](https://github.com/espressif/esp-matter) 與 [ESP-MQTT](https://github.com/espressif/esp-mqtt) 團隊。
- **Matter 與配對碼**　感謝 DavidvtWout 的 [esphome-matter](https://github.com/DavidvtWout/esphome-matter) 和 [connectedhomeip](https://github.com/DavidvtWout/connectedhomeip)、[Project CHIP](https://github.com/project-chip/connectedhomeip) 的貢獻者，以及 [wjtje](https://github.com/wjtje/QR-Code-generator-esphome) 與 [Project Nayuki](https://github.com/nayuki/QR-Code-generator) 提供的 QR Code 產生工具。
- **模擬測試與外殼**　感謝 [TaiSEIA Lab](https://github.com/shihkefa/taiseia-device-lab) 的測試參與者，以及 [Manifold](https://github.com/elalish/manifold)、[Trimesh](https://github.com/mikedh/trimesh) 與 [NumPy](https://github.com/numpy/numpy) 的開發團隊。

### 實測與問題回報

特別感謝三菱重工的 [b0rder](https://github.com/absalom-muc/MHI-AC-Ctrl/issues/10)，格力的 [gekkehenkie11](https://github.com/piotrva/esphome_gree_ac/issues/2#issuecomment-3016198954)、[piotrva](https://github.com/piotrva/esphome_gree_ac/issues/3#issuecomment-2108795867) 與 [lokomoti](https://github.com/piotrva/esphome_gree_ac/issues/3)，以及美的的 [Mooijman](https://github.com/esphome/esphome/issues/16601)、[codewise-nicolas](https://github.com/dudanov/MideaUART/issues/8)、[mwolter805](https://github.com/esphome/issues/issues/3355)、[all2beok](https://github.com/esphome/issues/issues/2528) 與 [wouterbouvy](https://github.com/esphome/issues/issues/2152)。也謝謝在這些討論中補充量測資料與協助排查的每一位朋友。

各專案的著作權與授權條款依原始來源為準。詳細資料見[協議來源與版本](universal_c6_components/appliance_auto/SOURCES.txt)、[家電元件授權文件](universal_c6_components/appliance_auto/)及 [Matter 元件授權](universal_c6_components/matter/LICENSE)。
