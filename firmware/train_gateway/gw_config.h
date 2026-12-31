// Gateway provisioning. Values come from the devices table (kind GATEWAY). NEVER commit real keys.
#pragma once
#define GW_ID       "RRG-0001"
#define GW_KEY_HEX  "0000000000000000000000000000000000000000000000000000000000000000"
#define APN         "internet"          // operator APN (e.g. M2M SIM APN)
#define MQTT_HOST   "mqtt.example.invalid"
#define MQTT_PORT   1883                // use 8883 + TinyGsmClientSecure in deployment
#define MQTT_USER   "RRG-0001"
#define MQTT_PASS   "change-me"
#define LORA_FREQ   866E6
