#include "radio.h"

#include <string.h>

#include "esp_event.h"
#include "esp_idf_version.h"
#include "esp_netif.h"
#include "esp_now.h"
#include "esp_wifi.h"
#include "nvs_flash.h"
#include "protocol.h"
#include "secrets.h"   // encryption keys made by flash.sh

static radio_recv_cb_t s_on_recv;
static radio_sent_cb_t s_on_sent;

static void on_recv(const esp_now_recv_info_t *info, const uint8_t *data, int len)
{
    if (s_on_recv) {
        s_on_recv(info->src_addr, data, len, info->rx_ctrl ? info->rx_ctrl->rssi : 0);
    }
}

// The send callback takes different arguments from ESP-IDF 5.5.
#if ESP_IDF_VERSION >= ESP_IDF_VERSION_VAL(5, 5, 0)
static void on_sent(const esp_now_send_info_t *info, esp_now_send_status_t status)
#else
static void on_sent(const uint8_t *mac, esp_now_send_status_t status)
#endif
{
    if (s_on_sent) {
        s_on_sent(status == ESP_NOW_SEND_SUCCESS);
    }
}

void radio_init(radio_recv_cb_t recv_cb, radio_sent_cb_t sent_cb)
{
    s_on_recv = recv_cb;
    s_on_sent = sent_cb;

    esp_err_t err = nvs_flash_init();   // Wi-Fi stores calibration data here
    if (err == ESP_ERR_NVS_NO_FREE_PAGES || err == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        ESP_ERROR_CHECK(nvs_flash_erase());
        err = nvs_flash_init();
    }
    ESP_ERROR_CHECK(err);

    ESP_ERROR_CHECK(esp_netif_init());
    ESP_ERROR_CHECK(esp_event_loop_create_default());
    wifi_init_config_t cfg = WIFI_INIT_CONFIG_DEFAULT();
    ESP_ERROR_CHECK(esp_wifi_init(&cfg));
    ESP_ERROR_CHECK(esp_wifi_set_storage(WIFI_STORAGE_RAM));
    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_STA));   // station mode, never joins a network
    ESP_ERROR_CHECK(esp_wifi_start());
    ESP_ERROR_CHECK(esp_wifi_set_channel(RADIO_CHANNEL, WIFI_SECOND_CHAN_NONE));
    // Long-range mode. Every board must use it.
    ESP_ERROR_CHECK(esp_wifi_set_protocol(WIFI_IF_STA, WIFI_PROTOCOL_LR));

    ESP_ERROR_CHECK(esp_now_init());
    ESP_ERROR_CHECK(esp_now_set_pmk(ESPNOW_PMK));   // primary key, protects the link keys
    ESP_ERROR_CHECK(esp_now_register_recv_cb(on_recv));
    ESP_ERROR_CHECK(esp_now_register_send_cb(on_sent));
}

void radio_add_peer(const uint8_t mac[6])
{
    if (esp_now_is_peer_exist(mac)) {
        return;
    }
    esp_now_peer_info_t peer = {
        .channel = 0,            // 0 means the current channel
        .ifidx = WIFI_IF_STA,
        .encrypt = true,
    };
    memcpy(peer.peer_addr, mac, ESP_NOW_ETH_ALEN);
    memcpy(peer.lmk, ESPNOW_LMK, ESP_NOW_KEY_LEN);   // link key, encrypts the packets
    ESP_ERROR_CHECK(esp_now_add_peer(&peer));
}

esp_err_t radio_send(const uint8_t mac[6], const void *data, size_t len)
{
    return esp_now_send(mac, data, len);
}
