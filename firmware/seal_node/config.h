// Per-device provisioning values. Generate them with "Register seal" in the console
// (Smart seals page) — the device key is displayed once. NEVER commit real keys.
// In hardware Version B the key lives inside an ATECC608B secure element instead.
#pragma once
#define DEVICE_ID      "RRS-A-0001"
#define SEAL_UID       "04A1B2C3D4E5F6"
#define DEVICE_KEY_HEX "0000000000000000000000000000000000000000000000000000000000000000"
#define FW_VERSION     "1.0.0"
#define LORA_FREQ      866E6
