# v0.6.23 接線

ESP32-C6 SuperMini 4MB，目前 UART 接腳如下：

| C6 端 | 家電通訊端 |
| --- | --- |
| GPIO20（TX） | RX |
| GPIO19（RX） | TX |
| GND | 通訊 GND |

訊號需經適用於該家電接口的電平轉換；供電也依接口規格處理。TaiSEIA、S21、CN105、X50A 的接頭腳序與電壓不可互相套用。

v0.6.21 起已交換 UART TX／RX GPIO。此目錄保留的 `alpha-climate-c6-wiring.png` 是歷史圖片，不能作為新版 GPIO 或所有品牌接頭的接線依據。目前不使用 SHT40。

自動偵測協議／訊號反相不代表能交換實體接線，也不會轉換電壓。
