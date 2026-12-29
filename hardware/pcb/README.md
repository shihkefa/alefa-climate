# AFW01 載板與零件表

正面絲印 **AFW01** 位於 ESP32-C6 SuperMini 下方，請在焊接前核對。專業版、標準版與製板用 Gerber 的字形一致。電路、焊盤、鑽孔和板框均維持原設計。

載板外接矩形為 **43 × 33.65 mm**，雙層，板厚 **1.6 mm**。控制器採用 ESP32-C6 SuperMini 4 MB。米家模組為選配。

| 用途 | 檔案 |
| --- | --- |
| 零件採購 | [BOM.csv](BOM.csv) 含載板、選配米家模組與 P19-H4 外殼配件 |
| 編輯 PCB | [嘉立創 EDA 專業版](AFW01-PCB.epro2?raw=true) 或 [標準版 JSON](AFW01-PCB.json?raw=true)。兩者均為獨立 PCB，未連動原理圖及元件庫 |
| 製作裸板 | [製板用 Gerber ZIP](AFW01-Gerber.zip?raw=true)，含銅層、阻焊層、絲印、板框與鑽孔資料 |
| 檢查焊盤 | [1∶1 定位圖](fit.pdf)，以實際尺寸列印並先量 50 mm 校正線。[焊盤表](pins.csv) 以正面左上為原點，單位 mm，X 向右、Y 向下，短橫線代表未接 |
| 核對方向 | [正面](layout.png) 和 [背面](bottom.png) 均以 USB-C 朝上。預覽依 Gerber 繪製，從正面左右翻到背面 |

![AFW01 正面銅層、焊盤與絲印預覽](layout.png)

## 組裝前

- **家電線束與 USB-C 不可同時連接。** 請由合格人員在斷電後作業。先拔掉家電整條線束，含電源、地和訊號，再接 USB-C。接回家電前先拔掉 USB-C。
- AFW01 共用一組 3.3 V，無隔離、電平轉換、反接、突波或防回灌保護。只接已確認隔離、限流且適合 U1 的直流電源。GPIO 端只用 3.3 V 邏輯。電平或隔離不符時必須另配適用的線束介面。
- U1 以尺寸與焊盤指定，請向供應商確認其輸入範圍、輸出能力及是否需要外加元件。載板未另配電容。請勿單憑外觀推斷可接受的輸入電壓。裝 C6 和 U5 前先以限流電源和假負載核對 3.3 V 極性、電壓與溫升。
- USB-C 供電也會把 3.3 V 加到 U1 輸出及選配的 U5。確認 U1 允許輸入斷開時輸出帶電、C6 允許外部 3.3 V 供電且板載穩壓器能負擔整組峰值電流。無法確認時，先將 C6 單獨燒錄，裝板後避免接 USB-C。回灌原理可參考 [Analog Devices AN-2582](https://www.analog.com/en/resources/app-notes/an-2582.html)。

## 焊接與腳位

1. 背面安裝 U1，USB-C 朝上時，左上 OUT−、右上 OUT+、左下 IN−、右下 IN+。核對四個電極及極性，避免底部裸銅接觸過孔。
2. 正面 C6 的 USB-C 朝板框缺口，左右各 10 個郵票孔平焊，無額外直針、跳線或飛線。請先比對手上的開發板腳位與定位圖。
3. 需要米家時先焊 U5，再裝端子台。僅使用已確認 PIN 25 由內部供電的 MHCB12G-B。U5 接地腳為 1、9、24、26、35。米家 UART 為 115200 8N1。
4. J1 進線口朝板外，端子貼底後焊接。這是唯一需要穿孔焊接的元件。端子和導光柱的尺寸可查閱 [Phoenix Contact 1727049](https://www.phoenixcontact.com/en-us/products/printed-circuit-board-terminal-mkds-1-5-381-1727049?type=pdf#page=4) 與 [Bivar PLP1-188-F](https://www.bivar.com/parts_content/Datasheets/PLP1-XXX-F.pdf)。

由正面看，USB-C 朝上，J1 由左至右為 **AUX、RX、TX、GND、VIN**。TX／RX 以控制器為準。

| 焊點 | 連到 | 用途 |
| --- | --- | --- |
| J1.5 AUX | GPIO18 | 一般 UART 留空，三菱重工 CNS 接 SCK |
| J1.4 RX | GPIO19 | 接家電 TX，CNS 接 MOSI |
| J1.3 TX | GPIO20 | 接家電 RX，CNS 接 MISO |
| J1.2 GND | C6 GND、U1 IN− / OUT−、U5 GND | 共地 |
| J1.1 VIN | U1 IN+ | 只進入降壓模組 |
| U1 OUT+ | C6 3V3、U5 PIN 14 | 穩壓後 3.3 V |
| U5 PIN 4 RX | GPIO6 TX | C6 傳至米家 |
| U5 PIN 3 TX | GPIO7 RX | 米家傳至 C6 |

## 製板核對

已比對兩種 PCB 來源、Gerber 上下銅層與鑽孔。共有 8 組連通網路、64 個焊盤、71 段銅線、12 個過孔、5 個端子腳孔及 2 個機械孔。板框為 12 段。圖面核對未涵蓋實際模組公差、供電負載、射頻與溫升測試。
