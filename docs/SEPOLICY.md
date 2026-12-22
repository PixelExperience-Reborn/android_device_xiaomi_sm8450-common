# SELinux mondrian на Android 17

## Решение (22.12.2026)

Qualcomm-часть стоковой политики OS3.0.8.0 — это политика Qualcomm sm8450:
656 из 664 её типов Qualcomm совпадают с `device_qcom_sepolicy_vndr_sm8450`.
Поэтому vendor-политика собирается как в стоке: политика Qualcomm плюс часть
Xiaomi поверх неё.

- `BoardConfigCommon.mk` подключает `device/qcom/sepolicy_vndr/sm8450/SEPolicy.mk`
  (ветка организации `port/a17-mondrian-sepolicy-20261222`). Для
  `TARGET_BOARD_PLATFORM := taro` он добавляет:
  - vendor-каталоги `generic/vendor/common`, `qva/vendor/common`,
    `qva/vendor/ssg`, `generic/vendor/taro`, `qva/vendor/taro`;
  - тестовые каталоги `*/vendor/test` — только для userdebug и eng;
  - system_ext- и product-политику из `device/qcom/sepolicy`
    (`generic/public`, `generic/private`, `generic/product/*`).
- Под Android 17 в `SEPolicy.mk` убраны `BOARD_SYSTEM_EXT_PREBUILT_DIR` и
  `BOARD_PRODUCT_PREBUILT_DIR`. В `build/make/core/config.mk` A17 они объявлены
  `KATI_obsolete_var`, и любое их использование останавливает сборку.
- QSSI-файл `device/qcom/sepolicy/SEPolicy.mk` **не подключается**: его
  `append.sh` переписывает prebuilt-политику прямо во время чтения makefile.
  В `device/qcom/sepolicy` есть одно изменение: `system_restricted_prop(vendor_persist_camera_prop)`.
  Тип объявлен так же, как в стоковом `system_ext_sepolicy.cil`.
- Аудит 04.11.2026 выделял правила `dontaudit` и права HAL DSP/QSPM для
  `untrusted_app`. Они в точности есть в стоковой политике тех же блобов (там
  `vendor_hal_dspmanager_client` включает `untrusted_app*`). Это поведение
  стока, а не чужое железо.
- Часть Xiaomi пишет `tools/gen_bringup_sepolicy.py` (ниже). Она не объявляет
  заново ни одного типа, атрибута HAL или ключа контекстов Qualcomm и AOSP 17.
  Повторный ключ с другим контекстом не проходит checkfc, с тем же — мёртвый груз.

## Часть Xiaomi (sepolicy/vendor)

`tools/gen_bringup_sepolicy.py` строит `sepolicy/vendor` обоих деревьев из
скомпилированной стоковой политики OS3.0.8.0 (`vendor/etc/selinux` OTA). Из
того, что нужно поставляемым службам, он пишет только то, чего нет в AOSP 17 и
в политике Qualcomm:

- домены и типы исполняемых файлов служб, которые запускают наши init-скрипты,
  с атрибутами HAL-серверов как в стоке, и переходы `init_daemon_domain`;
- переход `init → vendor_qti_init_shell` для служб, запускаемых через
  `/vendor/bin/sh` (как в стоке);
- метки исполняемых файлов из стокового `vendor_file_contexts`;
- стоковые метки `same_process_hal_file` поставляемых библиотек, которые
  грузятся в процессы приложений и платформы: Adreno GL/Vulkan/OpenCL,
  gralloc mapper, клиенты FastRPC, библиотеки MIUI Камеры из
  `public.libraries.txt` mondrian с их зависимостями и DSP-скелетами.
  `vendor_file` закрыт для core-доменов (приложения, `priv_app`), а этот тип
  платформенная политика разрешает отображать всем;
- `hwservice_contexts` и `service_contexts` HAL, объявленных в нашем VINTF;
- типы всех `context=` из fstab и init-скриптов дерева, с атрибутами и
  `associate` как в стоке. Сейчас все три — `firmware_file` (раздел `modem` на
  `/vendor/firmware_mnt`), `bt_firmware_file` (`bluetooth`) и
  `vendor_qmcs_file` (`qmcs`) — объявляет политика Qualcomm.
  Монтирование с контекстом, которого нет в политике, падает с EINVAL даже в
  permissive (`security_context_str_to_sid ... errno=-22`). До 28.11.2026 этих
  типов не было: раздел `modem` не монтировался ни в обычной загрузке, ни в
  recovery, и ADSP/CDSP/модем/IPA оставались без прошивки.

Типы, атрибуты и ключи контекстов, которые уже определяют AOSP 17
(`hal_*_default`, `rild`, `tee`, `same_process_hal_file`, `mediacodec`, ...) или
политика Qualcomm (домены служб и скриптов Qualcomm, метки `/dev`, типы
монтирования `firmware_file`, `bt_firmware_file`, `vendor_qmcs_file` с их
`associate`), не дублируются. Генератор принимает `--qcom-vendor` и
`--qcom-system`. Он падает, если дерево объявляет тип из тестовых каталогов
Qualcomm (они есть только в userdebug и eng). Правил `allow` в сгенерированном
файле нет.

init не запускает службу без перехода в домен даже в permissive, поэтому эти
объявления нужны с первой загрузки. Сборки userdebug/eng грузятся с
`androidboot.selinux=permissive` (bootconfig; init учитывает его только на
них), user остаётся enforcing.

Проверка: `tests/test_sepolicy.py`.

- Проверки, которым нужна политика Qualcomm, берут её из
  `PE_QCOM_SEPOLICY_VNDR` / `PE_QCOM_SEPOLICY`, из дерева исходников или из
  `.ci/`. CI scaffold-check выкачивает обе ветки.
- Актуальность сгенерированных файлов проверяется дополнительно с
  `PE_STOCK_ROOT` (распакованная OTA) и `PE_AOSP_SEPOLICY` (system/sepolicy).

Перед отправкой вся политика собиралась локально так же, как Soong A17
(userdebug и user):

- раздельная сборка plat/system_ext/product/vendor/odm с mapping и проверкой
  vendor против public-политики;
- монолитный `sepolicy_neverallows`;
- recovery;
- checkfc для file/service/hwservice/vndservice_contexts каждого раздела;
- checkseapp с neverallow платформы;
- пространство имён vendor-свойств;
- `sepolicy_tests.py` AOSP;
- insertkeys для `mac_permissions.xml`.

Проверка vendor seapp на coredomain (`checkseapp -c`) в сборке не включена.
`CHECK_VENDOR_SEAPP_VIOLATIONS` равен false при `PRODUCT_SHIPPING_API_LEVEL`
33: включается только выше 34. В стоке те же записи Qualcomm.

## Дальше

1. Первая загрузка: собрать отказы (`dmesg`, `logcat -b events | grep avc`).
2. Правила `allow` по каждому домену — минимальные, для подтверждённых
   потребителей; метки устройств `/dev`, sysfs, свойств и данных.
3. Переход на enforcing и проверка neverallow/CTS/VTS.
