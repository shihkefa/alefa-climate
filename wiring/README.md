# AFW01 端子接線

完整圖示見 [AFW01 接線與安裝指南 R5（PDF，7 頁）](../releases/v0.7.13/AFW01-Wiring-R5-zh-TW.pdf)。

從元件面看，USB-C 朝上，螺絲朝向自己，端子進線口朝下。J1 由左至右依序為 5 到 1。

| J1 | AFW01 | 一般 UART | 三菱重工 CNS |
| --- | --- | --- | --- |
| 5 AUX | GPIO18 | 留空 | SCK |
| 4 RX | GPIO19 | 家電 TX | MOSI |
| 3 TX | GPIO20 | 家電 RX | MISO |
| 2 GND | 共地 | 線束控制器側參考地 | 線束控制器側參考地 |
| 1 VIN | U1 輸入正極 | 經確認的直流電源 | 經確認的直流電源 |

**先斷電，拔除整條家電線束，再接 C6 的 USB-C。接回家電前先拔 USB-C。** AFW01 訊號僅限 3.3 V。請由合格人員依實機介面在線束端處理電平匹配與隔離。選配米家 12G 使用獨立的 GPIO6（TX）與 GPIO7（RX）。


## 無載板接法

[下載單頁 PDF](../releases/v0.7.13/AFW01-No-PCB-zh-TW.pdf) · [下載 PNG](AFW01-No-PCB-zh-TW.png?raw=true)

![AFW01 無載板供電、家電訊號與米家接線圖](AFW01-No-PCB-zh-TW.png)

- C6 正面 USB-C 朝上。一般 UART 用 GPIO20 接家電 RX、GPIO19 接家電 TX，GPIO18 懸空。三菱重工 CNS 使用 GPIO20 MISO、GPIO19 MOSI 和 GPIO18 SCK，不外接 CS。
- 先確認外部供電與降壓板規格。線束控制器側的直流正極接 IN+，負極接 IN-。量測 OUT+ 與 OUT- 的極性和 3.3 V 輸出，確認開發板允許由 3V3 供電後再接入。控制器側訊號與供電共地，禁止跨隔離接地。
- 米家為選配。GPIO6 接 PIN 4、GPIO7 接 PIN 3，PIN 14 接 3.3 V，PIN 1、9、24、26、35 接地。此圖只適用 PIN 25 已內部供電的 MHCB12G-B。
- 富士通 TFSXW1 相容接口使用 9600 8N1，韌體會對 TX、RX 雙向反相。請核對線束極性。
- 供電參考 [Espressif ESP32-C6 硬體設計指南](https://docs.espressif.com/projects/esp-hardware-design-guidelines/en/latest/esp32c6/schematic-checklist.html)及 [Analog Devices AN-2582](https://www.analog.com/en/resources/app-notes/an-2582.html)。
