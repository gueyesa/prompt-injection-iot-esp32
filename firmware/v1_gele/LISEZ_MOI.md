# Firmware v1 (gelé)

- `source/` : copie de `esp32_firmware/esp32_monitor/` au 23/11/2026 (le .ino a été modifié le 23/11 à 15:56 ; `secrets.h` réel NON copié, seul `secrets.h.example`).
- `esp32_monitor.ino.bin` / `.merged.bin` : compilation de CETTE source avec arduino-cli 1.5.1, `esp32:esp32:esp32` (core 3.2.1), le 23/11/2026.
- Limite : le binaire réellement flashé sur la carte n'est pas retrouvable (le cache de l'IDE est vide). L'empreinte ci-dessous est celle de la recompilation, pas une preuve de ce qui tourne sur la carte.
- ATTENTION : ces binaires contiennent la clé HMAC en clair (elle était dans le firmware). Ne pas les publier ni les versionner ; seules les empreintes (EMPREINTES.sha256) peuvent l'être.
