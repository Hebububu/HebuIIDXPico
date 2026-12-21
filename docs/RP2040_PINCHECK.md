# RP2040 핀 대조표

`pcb/check_main.py`가 보드에서 읽어 만든 표다. 핀 이름은 RP2040 데이터시트 §5.5.2 (Table 636~642), 넷은 HARDWARES.md §6의 GPIO 배치와 Raspberry Pi 'Hardware design with RP2040' 최소 설계를 기준으로 했다.

| 핀 | 데이터시트 이름 | 있어야 할 넷 | 보드의 넷 | 결과 |
|---:|---|---|---|---|
| 1 | IOVDD | +3V3 | +3V3 | 일치 |
| 2 | GPIO0 | BTN_T2 | BTN_T2 | 일치 |
| 3 | GPIO1 | BTN_T1 | BTN_T1 | 일치 |
| 4 | GPIO2 | KEY7 | KEY7 | 일치 |
| 5 | GPIO3 | KEY6 | KEY6 | 일치 |
| 6 | GPIO4 | KEY5 | KEY5 | 일치 |
| 7 | GPIO5 | KEY4 | KEY4 | 일치 |
| 8 | GPIO6 | KEY3 | KEY3 | 일치 |
| 9 | GPIO7 | KEY2 | KEY2 | 일치 |
| 10 | IOVDD | +3V3 | +3V3 | 일치 |
| 11 | GPIO8 | KEY1 | KEY1 | 일치 |
| 12 | GPIO9 | AUX4 | AUX4 | 일치 |
| 13 | GPIO10 | AUX3 | AUX3 | 일치 |
| 14 | GPIO11 | AUX2 | AUX2 | 일치 |
| 15 | GPIO12 | AUX1 | AUX1 | 일치 |
| 16 | GPIO13 | KEY_LED_IN | KEY_LED_IN | 일치 |
| 17 | GPIO14 | DET_A_SENSE | DET_A_SENSE | 일치 |
| 18 | GPIO15 | DET_B_SENSE | DET_B_SENSE | 일치 |
| 19 | TESTEN | GND | GND | 일치 |
| 20 | XIN | XIN | XIN | 일치 |
| 21 | XOUT | XOUT | XOUT | 일치 |
| 22 | IOVDD | +3V3 | +3V3 | 일치 |
| 23 | DVDD | +1V1 | +1V1 | 일치 |
| 24 | SWCLK | SWCLK | SWCLK | 일치 |
| 25 | SWD | SWDIO | SWDIO | 일치 |
| 26 | RUN | RUN | RUN | 일치 |
| 27 | GPIO16 | SDA_A | SDA_A | 일치 |
| 28 | GPIO17 | SCL_A | SCL_A | 일치 |
| 29 | GPIO18 | 비움 | 비움 | 일치 |
| 30 | GPIO19 | 비움 | 비움 | 일치 |
| 31 | GPIO20 | 비움 | 비움 | 일치 |
| 32 | GPIO21 | 비움 | 비움 | 일치 |
| 33 | IOVDD | +3V3 | +3V3 | 일치 |
| 34 | GPIO22 | TT_LED_A_IN | TT_LED_A_IN | 일치 |
| 35 | GPIO23 | 비움 | 비움 | 일치 |
| 36 | GPIO24 | 비움 | 비움 | 일치 |
| 37 | GPIO25 | 비움 | 비움 | 일치 |
| 38 | GPIO26 | SDA_B | SDA_B | 일치 |
| 39 | GPIO27 | SCL_B | SCL_B | 일치 |
| 40 | GPIO28 | TT_LED_B_IN | TT_LED_B_IN | 일치 |
| 41 | GPIO29 | 비움 | 비움 | 일치 |
| 42 | IOVDD | +3V3 | +3V3 | 일치 |
| 43 | ADC_AVDD | +3V3 | +3V3 | 일치 |
| 44 | VREG_VIN | +3V3 | +3V3 | 일치 |
| 45 | VREG_VOUT | +1V1 | +1V1 | 일치 |
| 46 | USB_DM | MCU_DN | MCU_DN | 일치 |
| 47 | USB_DP | MCU_DP | MCU_DP | 일치 |
| 48 | USB_VDD | +3V3 | +3V3 | 일치 |
| 49 | IOVDD | +3V3 | +3V3 | 일치 |
| 50 | DVDD | +1V1 | +1V1 | 일치 |
| 51 | QSPI_SD3 | QSPI_SD3 | QSPI_SD3 | 일치 |
| 52 | QSPI_SCLK | QSPI_SCLK | QSPI_SCLK | 일치 |
| 53 | QSPI_SD0 | QSPI_SD0 | QSPI_SD0 | 일치 |
| 54 | QSPI_SD2 | QSPI_SD2 | QSPI_SD2 | 일치 |
| 55 | QSPI_SD1 | QSPI_SD1 | QSPI_SD1 | 일치 |
| 56 | QSPI_SS | QSPI_SS | QSPI_SS | 일치 |
| 57 | GND | GND | GND | 일치 |
