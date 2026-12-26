// Copy to settings.h and fill in. Never share settings.h.
#pragma once
#define BLYNK_TEMPLATE_ID   "PUT_TEMPLATE_ID"
#define BLYNK_TEMPLATE_NAME "PUT_TEMPLATE_NAME"
#define BLYNK_AUTH_TOKEN    "PUT_ESP_TOKEN"
#define BLYNK_SERVER        "blynk.cloud"

#define WIFI_NAME     "PUT_WIFI_NAME"
#define WIFI_PASSWORD "PUT_WIFI_PASSWORD"

// Same value as "secret" in the PC's config.ini
#define LINK_SECRET "PUT_SHARED_SECRET"

// A free fixed address for the ESP, your router, and the subnet mask
#define ESP_IP     192, 168, 1, 50
#define ROUTER_IP  192, 168, 1, 1
#define SUBNET     255, 255, 255, 0
// The PC network card's MAC address (run: getmac /v)
#define PC_MAC     0x00, 0x00, 0x00, 0x00, 0x00, 0x00
