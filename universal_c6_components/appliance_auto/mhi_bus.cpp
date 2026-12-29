// ESP32-C6 D16/D17. Hardware SPI with internal CS derived from SCK idle.
// Based on the transport technique in hberntsen/mhi-ac-ctrl-esp32 (MHI-LICENSE).
#include "mhi_bus.h"
#include "driver/spi_slave.h"
#include "driver/rmt_rx.h"
#include "driver/gpio.h"
#include "soc/spi_periph.h"
#include "soc/gpio_sig_map.h"
#include "esp_rom_gpio.h"
#include "esphome/core/hal.h"
#include <atomic>
namespace esphome::appliance_auto::mhi {
namespace {
constexpr auto HOST=SPI2_HOST;
constexpr auto TX=GPIO_NUM_20, RX=GPIO_NUM_19, CLK=GPIO_NUM_18;
DMA_ATTR uint8_t input[36], output[36];
rmt_symbol_word_t symbols[288];
rmt_receive_config_t timing{};
std::atomic<uint32_t> last_clock{};
std::atomic<bool> clock_seen{}, enabled{};
QueueHandle_t samples;
portMUX_TYPE lock=portMUX_INITIALIZER_UNLOCKED;
Command pending;
TaskHandle_t worker;
constexpr uint32_t SYNC_BURST=1, CLOCK_HINT=2;
bool IRAM_ATTR idle(rmt_channel_handle_t channel,const rmt_rx_done_event_data_t *event,void *) {
  const int cs=FSPICS0_IN_IDX;
  esp_rom_gpio_connect_in_signal(GPIO_MATRIX_CONST_ONE_INPUT,cs,false);
  esp_rom_gpio_connect_in_signal(GPIO_MATRIX_CONST_ZERO_INPUT,cs,false);
  const size_t count=event->num_symbols;
  rmt_receive(channel,symbols,sizeof(symbols),&timing);
  BaseType_t wake=pdFALSE;
  if(count>=24) xTaskNotifyFromISR(worker,plausible_clock(count)?CLOCK_HINT:SYNC_BURST,eSetBits,&wake);
  return wake==pdTRUE;
}
Command take() {
  portENTER_CRITICAL(&lock);
  Command c=pending;
  pending={};
  portEXIT_CRITICAL(&lock);
  return c;
}
void run(void *) {
  Detector detector;
  bool driving=false, first=true, short_only=false;
  Command pair;
  spi_slave_transaction_t t{};
  t.length=sizeof(input)*8; t.rx_buffer=input; t.tx_buffer=output;
  // First burst synchronizes the virtual CS. Only one descriptor is ever
  // outstanding. A timeout must not resubmit a DMA buffer still in use.
  uint32_t hints=0;
  xTaskNotifyWait(0,UINT32_MAX,&hints,portMAX_DELAY);
  if(hints&CLOCK_HINT) {last_clock=millis(); clock_seen=true;}
  for(;;) {
    if(spi_slave_queue_trans(HOST,&t,portMAX_DELAY)!=ESP_OK) break;
    spi_slave_transaction_t *done=nullptr;
    esp_err_t result;
    do {
      const uint32_t limit=wait_ms(millis(),detector.last,driving,enabled.load());
      result=spi_slave_get_trans_result(HOST,&done,pdMS_TO_TICKS(limit));
      uint32_t now=millis();
      if(xTaskNotifyWait(0,UINT32_MAX,&hints,0)==pdTRUE && (hints&CLOCK_HINT)) {
        last_clock=now; clock_seen=true;
      }
      if(driving && (!enabled || uint32_t(now-detector.last)>=STALE_MS)) {
        if(detector.extended && detector.bytes==20 && !detector.established) short_only=true;
        passive(); driving=false; detector={}; pair={}; take(); first=true;
      }
    } while(result==ESP_ERR_TIMEOUT);
    if(result!=ESP_OK || done!=&t) break;
    Sample s;
    if(!decode(input,t.trans_len,millis(),s)) {
      detector.invalid();
      if(driving) { passive(); driving=false; }
      take(); pair={}; first=true;
      continue;
    }
    last_clock=s.at; clock_seen=true;
    if(s.bytes==33) short_only=false;
    bool ready=detector.feed(s,short_only);
    // On first identification we only listen. Negotiate length on the
    // next boot with a known profile, never during UART discovery.
    if(!enabled) {
      if(detector.count>=3) xQueueOverwrite(samples,&s);
      continue;
    }
    if(detector.count<3) {
      if(driving) passive();
      driving=false; first=true; pair={}; take();
      continue;
    }
    if(ready) xQueueOverwrite(samples,&s);
    if(first) pair=take();
    if(!ready) pair={};
    reply(output,detector.extended,first,s,pair);
    first=!first;
    if(!driving) {
      esp_rom_gpio_connect_out_signal(TX,spi_periph_signal[HOST].spiq_out,false,false);
      driving=true;
    }
  }
  if(driving) passive();
  vTaskDelete(nullptr);
}
}
void submit(Command c) {
  portENTER_CRITICAL(&lock);
  pending.merge(c);
  portEXIT_CRITICAL(&lock);
}
bool latest(Sample &s) { return samples && xQueueReceive(samples,&s,0)==pdTRUE; }
bool clock_recent(uint32_t now) {
  const int32_t age=int32_t(now-last_clock.load());
  return clock_seen && age>=-10 && age<1200;
}
void passive() {
  gpio_set_direction(TX,GPIO_MODE_INPUT);
  gpio_set_pull_mode(TX,GPIO_PULLUP_ONLY);
}
void silence() { enabled=false; take(); }
bool start(bool commissioned) {
  enabled=commissioned;
  passive();
  // Route input signals explicitly. IDF dual-I/O bus initialization would
  // briefly configure MOSI as an output on the shared appliance RX wire.
  spi_bus_config_t bus{};
  bus.mosi_io_num=bus.miso_io_num=bus.sclk_io_num=-1;
  bus.quadwp_io_num=bus.quadhd_io_num=-1;
  bus.data4_io_num=bus.data5_io_num=bus.data6_io_num=bus.data7_io_num=-1;
  bus.flags=SPICOMMON_BUSFLAG_GPIO_PINS|SPICOMMON_BUSFLAG_SLAVE;
  spi_slave_interface_config_t slave{};
  slave.spics_io_num=-1; slave.flags=SPI_SLAVE_BIT_LSBFIRST;
  slave.queue_size=1; slave.mode=3;
  if(spi_slave_initialize(HOST,&bus,&slave,SPI_DMA_CH_AUTO)!=ESP_OK) return false;
  auto &sig=spi_periph_signal[HOST];
  esp_rom_gpio_connect_in_signal(GPIO_MATRIX_CONST_ONE_INPUT,sig.spics_in,false);
  esp_rom_gpio_connect_in_signal(RX,sig.spid_in,false);
  rmt_rx_channel_config_t cfg{};
  cfg.gpio_num=CLK; cfg.clk_src=RMT_CLK_SRC_DEFAULT;
  cfg.resolution_hz=1000000; cfg.mem_block_symbols=SOC_RMT_MEM_WORDS_PER_CHANNEL;
  rmt_channel_handle_t channel=nullptr;
  rmt_rx_event_callbacks_t cb{};
  cb.on_recv_done=idle;
  timing.signal_range_min_ns=1000;
  timing.signal_range_max_ns=1000000;
  samples=xQueueCreate(1,sizeof(Sample));
  if(samples && rmt_new_rx_channel(&cfg,&channel)==ESP_OK &&
     rmt_rx_register_event_callbacks(channel,&cb,nullptr)==ESP_OK && rmt_enable(channel)==ESP_OK) {
    gpio_set_pull_mode(CLK,GPIO_PULLUP_ONLY);
    esp_rom_gpio_connect_in_signal(CLK,sig.spiclk_in,false);
    if(xTaskCreate(run,"mhi_spi",3072,nullptr,10,&worker)==pdPASS) {
      if(rmt_receive(channel,symbols,sizeof(symbols),&timing)==ESP_OK) return true;
      vTaskDelete(worker);
    }
    rmt_disable(channel);
  }
  if(channel) rmt_del_channel(channel);
  if(samples) { vQueueDelete(samples); samples=nullptr; }
  spi_slave_free(HOST);
  return false;
}
}  // namespace esphome::appliance_auto::mhi
