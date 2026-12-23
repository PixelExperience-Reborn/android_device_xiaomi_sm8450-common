# Стоковые блобы на Android 17: фиксапы, шимы, config.fs

Стоковый vendor OS3.0.8.0 собран под Android 12. Сборка Android 17 проверяет
каждый блоб (`check_elf_file`), каждый `.rc` (`host_init_verifier`) и каждый
XML (`xmllint`), поэтому то, что изменилось в платформе с тех пор, видно ещё
до прошивки. Блобы не хранятся в репозиториях: `tools/extract_proprietary.py`
берёт их из официального OTA (сверяя SHA-256), затем применяет к копии
`tools/blob_fixups.py`. Что изменено, записывается в
`vendor/xiaomi/*/proprietary/provenance.json`.

## Что нужно блобам

| Блоб | Что изменилось в Android 17 | Решение |
|---|---|---|
| `android.hardware.security.keymint-service-qti`, `libqtikeymint.so` | `IRemotelyProvisionedComponent` вынесен из библиотеки keymint в `android.hardware.security.rkp` (keymint-V1 её не импортирует). Без неё сервис KeyMint не загрузится: не будет ключей и расшифровки `/data` | `add_needed android.hardware.security.rkp-V1-ndk.so` |
| `libcamxcommonutils.so`, `hw/com.qti.chi.override.so`, `libmialgoengine.so` (камера) | `SetTaskProfiles` раньше был с C-линковкой, теперь C++-перегрузки | `add_needed libprocessgroup_shim.so` (`compat/libprocessgroup_shim.cpp`) |
| `libMiVideoFilter.so`, `libTrueSight.so`, `libalAILDC.so`, `libalLDC.so`, `libalhLDC.so` | `libnativewindow` для vendor собирается без версий символов (LLNDK `unversioned`) | импорты версии `LIBNATIVEWINDOW` делаются неверсионными; на устройстве они связываются с версией по умолчанию в настоящей библиотеке |
| `libcom.xiaomi.grallocutils.so`, `libgpu_tonemapper.so`, `libmis_plugin_vidhance.so` | блобы сами создают `android::GraphicBuffer`: `operator new` на размер Android 12 (0x100 байт), затем конструктор libui. С Android 16 в конце объекта есть `DependencyMonitor` (имя, мьютекс, кольцевой буфер), и конструктор Android 17 пишет далеко за 0x100 байт, портя кучу | выделение увеличено до 0x1000 байт (`mov w0, #0x100` → `#0x1000`, 7 мест, за каждым следуют `operator new` и конструктор GraphicBuffer); `add_needed libui_shim.so` (`compat/libui_shim.cpp`): собирается вместе с блобами и проверяет `static_assert`-ом по заголовкам Android 17, что 0x1000 хватает |
| `system_ext/lib64/libcamera_algoup_jni.xiaomi.so`, `libcamera_mianode_jni.xiaomi.so` (MIUI Камера) | подключают Surface к CPU виртуальным вызовом через слот 43 vtable `android::Surface` Android 15 (`connect(int, sp<IProducerListener>, bool)`); у Android 17 другие слоты, и нет `BnProducerListener::onBufferDetached(int)` | загрузка слота заменена на слот 23, `Surface::connect(int)` (`ldr x8, [x8, #0x158]` → `#0xb8`): то же подключение с пустым слушателем; `add_needed libgui_shim.so` (`compat/libgui_shim.cpp`): экспортирует `onBufferDetached(int)` и при загрузке сверяет слот 23 с `Surface::connect(int)` настоящей libgui, иначе останавливает процесс с понятной ошибкой |
| `system_ext/lib64/libcamera_algoup_jni.xiaomi.so` (MIUI Камера) | `MiCamAlgoInterfaceJNI.init` сначала пробует старый интерфейс движка (`Jni_Init_V10`): грузит `/vendor/lib64/libmialgoengine.so` через sphal и без проверки вызывает `dlsym("MI_open_lib")`, которого в стоковом движке нет. В стоке загрузку запрещает SELinux (priv_app не может отображать `vendor_file`), и всегда работает `Jni_Init_V11` (`miOpenLib` из `libmicampostproc_client.so`, `IMiPostProcService`). Без этого запрета (permissive) приложение вызывало адрес 0 (SIGSEGV при запуске) | вызов `bl Jni_Init_V10` (0xa784) заменён на `mov w0, #-1`: init сразу идёт в V11 с теми же аргументами, как в стоке |
| `vendor.xiaomi.hardware.vibratorfeature.service` (вибрация HyperOS) | в конструкторе `IVibrator` запускает потоки (`android::Thread::run`) объектов, которыми ещё не владеет ни один `sp<>`. `Thread::run` Android 12 (VNDK v31) брал первую сильную ссылку сам (`mHoldSelf = this`), Android 17 берёт её через `sp::fromExisting`, и `incStrongRequireStrong` останавливает процесс («isn't already owned»). HAL падал при каждом запуске, не регистрировал `IVibrator/vibratorfeature`, а system_server бесконечно ждал эту объявленную службу: загрузка не выходила из анимации | `add_needed libutils_thread_shim.so` **первой** (`compat/libutils_thread_shim.cpp`): для ещё не принадлежащего никому объекта берёт первую ссылку, вызывает настоящий `Thread::run` libutils (`dlsym(RTLD_NEXT)`) и отпускает свою: потоком владеет сам поток, как в Android 12. Остальные объекты идут в libutils без изменений |
| `etc/camera/mondrian_*motiontuning.xml`, `pureView_parameter.xml` | битый XML у Xiaomi (`<?xml=version`, атрибуты без кавычек) | правка только этих мест, остальное (в том числе CRLF) не меняется |
| `etc/media_codecs_cape.xml` | подключает `media_codecs_google_{audio,c2,telephony}.xml`, которых в сборке нет (программные кодеки AOSP объявляет APEX swcodec) | эти `Include` удаляются |
| `etc/audio_policy_engine_stream_volumes.xml` (кривые громкости HyperOS для движка AOSP 17, mondrian) | кроме пяти категорий устройств AOSP (`Volume.h`: наушники, динамик, разговорный динамик, внешние, слуховые аппараты) у Xiaomi есть кривые `USB`, `A2DP` и `*_CE`, которые читает только аудиополитика MIUI; движок AOSP пропускал бы каждую с ошибкой | эти кривые удаляются; USB- и Bluetooth-наушники в Android 17 и так берут кривые категории наушников. В каждой из 12 групп остаются все пять категорий |
| `product/etc/displayconfig/display_id_4630946545580055170.xml` (дисплей mondrian) | в схеме Android 17 (`display-device-config.xsd`) у `highBrightnessMode` больше нет `thermalStatusLimit`; парсер его пропустил бы | строка удаляется, остальной файл проходит проверку по схеме A17 |

`add_needed` по умолчанию добавляет библиотеки после своих; с `first=True` — перед ними: загрузчик связывает импорт с первой библиотекой в порядке DT_NEEDED (в ширину), где есть символ, так что шим подменяет функцию нужной библиотеки и вызывает оригинал через `dlsym(RTLD_NEXT)`.

`add_needed` работает так же, как patchelf: свободных записей в `.dynamic` у
блобов нет, поэтому в конец файла добавляется сегмент `PT_LOAD` (RW) с новыми
`.dynstr` и `.dynamic`. Старые смещения строк остаются верными. На новый сегмент
перенаправляются `PT_DYNAMIC`, `DT_STRTAB`/`DT_STRSZ` и заголовки секций, как
того требует `ElfReader` bionic. Тесты (`tests/test_blob_fixups.py`) собирают
библиотеку и исполняемый файл с неразрешённым символом, и загрузчик хоста
действительно загружает их после фиксапа. На стоковых файлах тесты проверяют
то же, что проверяет bionic.

## init: пользователи и HIDL-интерфейсы

- `config.fs` (`TARGET_FS_CONFIG_GEN`) задаёт стоковые AID (`vendor_qti_diag`,
  `vendor_qrtr`, `vendor_rfs`, ... 2901–2909) и права и capabilities стоковых
  демонов (`pd-mapper`, `cnd`, `pm-service`, `sensors.qti`, `loc_launcher`,
  IMS, Bluetooth и другие). Генератор Android 17 строит из него `passwd` и
  `fs_config_files`, совпадающие со стоковыми. Без этого `.rc` не прошли бы
  проверку, а демоны остались бы без нужных capabilities.
- `prebuilt_hidl_interfaces` (`Android.bp` здесь и в mondrian) объявляет
  HIDL-интерфейсы стоковых служб, которые есть только в виде блобов
  (`vendor.display.color`, `AGMIPC`, `dsp`, `limits`, интерфейсы камеры), чтобы
  init-проверка знала строки `interface` в их `.rc`.
